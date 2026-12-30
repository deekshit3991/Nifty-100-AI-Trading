"""Read an NSE shareholding file: how much promoters and institutions hold, and how much promoters have pledged.

Files changed shape in 2025: older ones write 73.97 for a percentage and newer ones 0.7397, and most names differ.
Zero pledges are often simply left out, so a missing figure counts as zero only when the file says there are none.
"""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from defusedxml import ElementTree

from . import SourceError
from .xbrl import XBRLDI, XBRLI

PROMOTERS, FOREIGN, DOMESTIC = ("ShareholdingOfPromoterAndPromoterGroupMember", "InstitutionsForeignMember",
                                "InstitutionsDomesticMember")
MUTUAL = ("MutualFundsOrUtiMember", "MutualFundsOrUTIMember")  # the capitals changed in 2025
HELD = "ShareholdingAsAPercentageOfTotalNumberOfShares"
PLEDGED = ("EncumberedShareUnderPledgedAsPercentageOfTotalNumberOfShares", "PledgedOrEncumberedSharesHeldAsPercentageOfTotalNumberOfShares")
ANY_PLEDGE = ("WhetherAnySharesHeldByPromotersAreEncumberedUnderPledged", "WhetherAnySharesHeldByPromotersArePledgeOrOtherwiseEncumbered")


@dataclass(frozen=True)
class Owners:
    pledged_pct: Decimal | None  # of the promoters' own shares
    foreign_pct: Decimal | None
    domestic_pct: Decimal | None
    mutual_pct: Decimal | None = None  # part of domestic_pct


def parse(content: bytes, promoter_pct: Decimal) -> Owners:
    try:
        root = ElementTree.fromstring(content)
    except Exception as e:
        raise SourceError(f"Shareholding file is not readable XML: {type(e).__name__}")
    groups = {}
    for c in root.iter(XBRLI + "context"):
        members = [(m.text or "").split(":")[-1].strip() for m in c.iter(XBRLDI + "explicitMember")]
        if len(members) == 1 and not any(True for _ in c.iter(XBRLDI + "typedMember")):
            groups[c.get("id")] = members[0]
    values, answers = {}, {}
    for e in root:
        tag, text = e.tag.split("}")[-1], (e.text or "").strip()
        if tag in ANY_PLEDGE:
            answers[tag] = text.lower()
        elif (group := groups.get(e.get("contextRef"))) and (tag == HELD or tag in PLEDGED):
            try:
                values.setdefault((group, "held" if tag == HELD else "pledged"), Decimal(text))
            except InvalidOperation:
                pass
    held = {g: v for (g, kind), v in values.items() if kind == "held"}
    if not held:
        raise SourceError("Shareholding file has no totals")
    # Fractions or percentages? The groups never add up to more than the whole company.
    scale = 100 if max(held.values()) <= 1 and any(t.startswith("Encumbered") or "Encumbered" in t for t in _tags(root)) else 1
    if promoter_pct and held.get(PROMOTERS) and abs(held[PROMOTERS] * scale - promoter_pct) > 1:
        raise SourceError(f"Promoters hold {held[PROMOTERS] * scale}% in the file and {promoter_pct}% in the listing")
    pledged = values.get((PROMOTERS, "pledged"))
    if pledged is not None:
        pledged *= scale
    elif not promoter_pct or (answers and set(answers.values()) <= {"false", "no"}):
        pledged = Decimal(0)
    pct = lambda g: held[g] * scale if g in held else None
    mutual = next((pct(g) for g in MUTUAL if g in held), Decimal(0) if DOMESTIC in held else None)
    return Owners(pledged, pct(FOREIGN), pct(DOMESTIC), mutual)


def _tags(root):
    return (e.tag.split("}")[-1] for e in root)

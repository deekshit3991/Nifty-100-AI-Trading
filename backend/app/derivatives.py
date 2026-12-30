"""Open interest and options for a company's page, worked out on request."""
from math import sqrt

from sqlalchemy import func, select

from .models import CorporateAction, FutureBar, Instrument, MarketBar, OptionStrike, OptionSummary


def open_interest(s, i: Instrument) -> list[dict]:
    """Open interest of all futures months together, in today's shares.

    After a split or bonus Kite restates past futures prices but not past open interest, so that is done here.
    """
    F = FutureBar
    rows = s.execute(select(F.session_date, func.sum(F.oi)).where(
        F.instrument_id == i.id).group_by(F.session_date).order_by(F.session_date)).all()
    if not rows:
        return []
    splits = s.execute(select(CorporateAction.ex_date, CorporateAction.price_factor).where(
        CorporateAction.instrument_id == i.id, CorporateAction.price_factor > 0,
        CorporateAction.ex_date <= rows[-1][0])).all()
    spot = dict(s.execute(select(MarketBar.session_date, MarketBar.close).where(
        MarketBar.instrument_id == i.id, MarketBar.interval == "day")).all())
    out = []
    for day, oi in rows:
        factor = 1.0
        for ex, f in splits:
            if day < ex:
                factor *= float(f)
        out.append({"date": day, "oi": round(float(oi) / factor), "spot": spot.get(day)})
    return out


def just_expired(s, i: Instrument) -> bool:
    """On the first day of a new month the expired contracts drop out, so the total falls without anyone selling."""
    last = list(s.scalars(select(FutureBar.oi).where(FutureBar.instrument_id == i.id, FutureBar.position == 1).order_by(
        FutureBar.session_date.desc()).limit(2)))
    return len(last) == 2 and last[0] > last[1] * 2


def latest_options(s, i: Instrument) -> dict | None:
    O, K = OptionSummary, OptionStrike
    session = s.scalar(select(func.max(O.session_date)).where(O.instrument_id == i.id))
    if not session:
        return None
    strikes: dict = {}
    for k in s.scalars(select(K).where(K.instrument_id == i.id, K.session_date == session).order_by(K.strike)):
        strikes.setdefault(k.expiry, []).append({c: getattr(k, c) for c in (
            "strike", "call_oi", "call_volume", "call_price", "call_iv", "put_oi", "put_volume", "put_price", "put_iv")})
    out = []
    for o in s.scalars(select(O).where(O.instrument_id == i.id, O.session_date == session).order_by(O.expiry)):
        iv = o.implied_volatility and float(o.implied_volatility)
        out.append({
            "expiry": o.expiry, "spot": o.spot, "future_price": o.future_price, "call_oi": o.call_oi, "put_oi": o.put_oi,
            "put_call_ratio": o.put_oi / o.call_oi if o.call_oi else None, "implied_volatility": iv,
            # One standard deviation: about two moves in three should stay inside it.
            "expected_move": iv * sqrt((o.expiry - session).days / 365) if iv else None,
            "top_call_strike": o.top_call_strike, "top_put_strike": o.top_put_strike, "strikes": strikes.get(o.expiry, [])})
    return {"session": session, "expiries": out}


def derivatives(s, i: Instrument) -> dict:
    return {"open_interest": open_interest(s, i), "just_expired": just_expired(s, i), "options": latest_options(s, i)}

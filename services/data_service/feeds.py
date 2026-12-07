"""Mock live API feed connectors with cache TTL and staleness checks."""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from services.common.config import DATA_PACK_DIR, FIXED_NOW, TODAY_STR


class WeatherFeedConnector:
    """Weather API connector backed by feeds/weather/<district>.json with TTL cache."""

    def __init__(self, data_pack_dir: Path = DATA_PACK_DIR) -> None:
        self.weather_dir = data_pack_dir / "feeds" / "weather"
        self._cache: dict[str, tuple[datetime, dict[str, Any]]] = {}

    def list_districts(self) -> list[str]:
        return sorted(p.stem for p in self.weather_dir.glob("*.json"))

    def get_forecast(self, district: str) -> dict[str, Any] | None:
        key = district.strip().lower()
        now = FIXED_NOW
        if key in self._cache:
            expires_at, payload = self._cache[key]
            if now <= expires_at:
                return payload

        path = self.weather_dir / f"{key}.json"
        if not path.exists():
            return None

        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)

        ttl_min = int(data.get("cache_ttl_minutes", 60))
        fetched_at = datetime.fromisoformat(data["fetched_at"])
        age_minutes = max(0, int((now - fetched_at).total_seconds() // 60))
        data["_meta"] = {
            "source_file": f"feeds/weather/{key}.json",
            "fetched_at": data["fetched_at"],
            "age_minutes": age_minutes,
            "cache_ttl_minutes": ttl_min,
            "is_fresh": age_minutes <= ttl_min,
        }
        self._cache[key] = (fetched_at + timedelta(minutes=ttl_min), data)
        return data

    def check_spray_safety(self, district: str, target_date: str) -> dict[str, Any]:
        """Evaluate pesticide_safety_policy rules: rain >=50% within 6h or wind > 15 km/h."""
        fc = self.get_forecast(district)
        if not fc:
            return {
                "found": False,
                "safe_to_spray": False,
                "reason": f"No weather feed available for {district}.",
            }
        day = next(
            (d for d in fc.get("forecast", []) if d.get("date") == target_date), None
        )
        if not day:
            return {
                "found": False,
                "safe_to_spray": False,
                "reason": f"No forecast entry for {target_date} in {district}.",
            }
        rain_pct = float(day.get("rain_probability_pct", 0))
        wind_kmph = float(day.get("wind_kmph", 0))
        hourly = day.get("hourly_rain_probability_pct")
        max_6h_rain = rain_pct
        if isinstance(hourly, list) and hourly:
            # Peak consecutive 6-hour (two 3h blocks) rain probability
            max_6h_rain = max(hourly)

        reasons = []
        if rain_pct >= 50 or max_6h_rain >= 50:
            reasons.append(f"rain probability {int(rain_pct)}% (>= 50% threshold)")
        if wind_kmph > 15:
            reasons.append(f"wind speed {int(wind_kmph)} km/h (> 15 km/h threshold)")

        return {
            "found": True,
            "district": fc["district"],
            "date": target_date,
            "rain_probability_pct": int(rain_pct),
            "rain_mm": day.get("rain_mm", 0.0),
            "wind_kmph": int(wind_kmph),
            "temp_min_c": day.get("temp_min_c"),
            "temp_max_c": day.get("temp_max_c"),
            "humidity_pct": day.get("humidity_pct"),
            "hourly_rain_probability_pct": hourly,
            "safe_to_spray": len(reasons) == 0,
            "reasons": reasons,
            "source": fc["_meta"]["source_file"],
            "fetched_at": fc["fetched_at"],
        }


class PriceFeedConnector:
    """Latest mandi price feed connector backed by feeds/prices_latest.json."""

    def __init__(self, data_pack_dir: Path = DATA_PACK_DIR) -> None:
        self.prices_path = data_pack_dir / "feeds" / "prices_latest.json"

    def get_all_latest(self) -> dict[str, Any]:
        with open(self.prices_path, encoding="utf-8") as fh:
            data = json.load(fh)
        records = []
        for rec in data.get("records", []):
            is_stale = bool(rec.get("stale_test")) or (rec.get("date", "") < TODAY_STR)
            rec_copy = dict(rec)
            rec_copy["is_stale"] = is_stale
            if is_stale:
                rec_date = datetime.strptime(rec["date"], "%Y-%m-%d").date()
                now_date = datetime.strptime(TODAY_STR, "%Y-%m-%d").date()
                rec_copy["days_old"] = (now_date - rec_date).days
            else:
                rec_copy["days_old"] = 0
            records.append(rec_copy)
        return {
            "source": data.get("source"),
            "fetched_at": data.get("fetched_at"),
            "records": records,
        }

    def lookup(self, mandi: str | None = None, commodity: str | None = None) -> list[dict[str, Any]]:
        all_data = self.get_all_latest()
        out = []
        for r in all_data["records"]:
            if mandi and mandi.lower() not in r["mandi"].lower():
                continue
            if commodity and commodity.lower() not in r["commodity"].lower():
                continue
            out.append(r)
        return out

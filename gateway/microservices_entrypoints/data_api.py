"""Standalone Data & Feeds microservice for Docker Compose."""
from __future__ import annotations

from fastapi import FastAPI
from services.data_service.db import init_database
from services.data_service.feeds import PriceFeedConnector, WeatherFeedConnector
from services.data_service.quality_audit import run_data_quality_audit

app = FastAPI(title="KisanVaani Data & Feeds Service")
init_database()
weather = WeatherFeedConnector()
prices = PriceFeedConnector()


@app.get("/health")
def health():
    return {"status": "ok", "districts": weather.list_districts()}


@app.get("/weather/{district}")
def get_weather(district: str):
    return weather.get_forecast(district) or {"error": "not found"}


@app.get("/prices/latest")
def get_prices():
    return prices.get_all_latest()


@app.get("/audit")
def get_audit():
    return run_data_quality_audit()

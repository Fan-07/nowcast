"""A pretend internet for service and API tests: Open-Meteo, Photon, OSRM and Google.

Use with respx: `respx.route().mock(side_effect=web.handle)`.
"""

import json
from datetime import UTC, datetime
from itertools import pairwise

import httpx
from helpers import BASE, HOUR, NOW
from nowcast.geo import distance_km

PHOTON = [
    {
        "properties": {
            "name": "Louvre",
            "street": "Rue de Rivoli",
            "city": "Paris",
            "country": "France",
        },
        "geometry": {"coordinates": [2.3376, 48.8606]},
    }
]


def iso(t: int) -> str:
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def google_weather(kind: str = "CLEAR", mm: float = 0.0, percent: int = 0) -> dict:
    return {
        "isDaytime": True,
        "weatherCondition": {"type": kind},
        "temperature": {"degrees": 21.0},
        "feelsLikeTemperature": {"degrees": 20.0},
        "relativeHumidity": 51,
        "uvIndex": 3,
        "cloudCover": 10,
        "precipitation": {
            "probability": {"percent": percent, "type": "RAIN"},
            "qpf": {"quantity": mm, "unit": "MILLIMETERS"},
        },
        "airPressure": {"meanSeaLevelMillibars": 1019.1},
        "visibility": {"distance": 16},
        "wind": {"direction": {"degrees": 335}, "speed": {"value": 10}, "gust": {"value": 19}},
    }


GOOGLE = {
    "currentConditions:lookup": {"currentTime": iso(NOW)} | google_weather(),
    "forecast/hours:lookup": {
        "forecastHours": [
            {"interval": {"startTime": iso(BASE + h * HOUR), "endTime": iso(BASE + (h + 1) * HOUR)}}
            | (google_weather("HEAVY_RAIN", 6, 90) if h == 2 else google_weather())
            for h in range(24)
        ]
    },
    "forecast/minutes:lookup": {
        "segments": [
            {
                "timeFrame": {"startTime": iso(NOW + m * 60), "endTime": iso(NOW + m * 60 + 120)},
                "probability": 80,
                "qpf": {"quantity": 0.1 if m >= 20 else 0},
            }
            for m in range(0, 360, 2)
        ]
    },
    "places:autocomplete": {
        "suggestions": [
            {
                "placePrediction": {
                    "placeId": "ChIJ_1",
                    "structuredFormat": {
                        "mainText": {"text": "Louvre Museum"},
                        "secondaryText": {"text": "Paris, France"},
                    },
                }
            }
        ]
    },
    "places/ChIJ_1": {
        "displayName": {"text": "Louvre Museum"},
        "location": {"latitude": 48.8606, "longitude": 2.3376},
    },
    "geocode/json": {
        "status": "OK",
        "results": [
            {"types": ["plus_code"], "formatted_address": "X+1 Paris"},
            {
                "types": ["street_address"],
                "formatted_address": "10 Rue de Rivoli, 75004 Paris, France",
                "address_components": [{"long_name": "Paris", "types": ["locality", "political"]}],
            },
        ],
    },
    "v2:computeRoutes": {
        "routes": [
            {
                "legs": [
                    {
                        "duration": "1200s",
                        "steps": [
                            {
                                "staticDuration": "400s",
                                "distanceMeters": 5000,
                                "polyline": {
                                    "geoJsonLinestring": {
                                        "coordinates": [[2.35, 48.85], [2.35, 48.9]]
                                    }
                                },
                                "navigationInstruction": {
                                    "maneuver": "DEPART",
                                    "instructions": "Head north",
                                },
                            },
                            {
                                "staticDuration": "600s",
                                "distanceMeters": 7000,
                                "polyline": {
                                    "geoJsonLinestring": {
                                        "coordinates": [[2.35, 48.9], [2.45, 48.9]]
                                    }
                                },
                                "navigationInstruction": {
                                    "maneuver": "TURN_RIGHT",
                                    "instructions": "Turn right",
                                },
                            },
                        ],
                    }
                ]
            }
        ]
    },
}
WET = [0, 0, 0, 0, 0, 6, 6, 6, 0, 0, 0, 0]  # 6 mm/h for the hours BASE+1h .. BASE+4h


class FakeWeb:
    def __init__(self):
        self.rain: dict[str, list[float]] = {}  # model -> mm per hour from BASE - 3 h
        self.roads = True
        self.fail: set[str] = (
            set()
        )  # "google", "minutes", "open_meteo", "air", "bicycle", "walk", "radar"
        self.calls: list[httpx.Request] = []
        self.route_asks: list[dict] = []  # bodies sent to Google Routes

    def count(self, host: str) -> int:
        return sum(r.url.host == host for r in self.calls)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        host, path, q = request.url.host, request.url.path, dict(request.url.params)
        if host == "api.open-meteo.com":
            return self.open_meteo(q)
        if host == "air-quality-api.open-meteo.com":
            if "air" in self.fail:
                return httpx.Response(500)
            return httpx.Response(200, json={"current": {"us_aqi": 41.6}})
        if host == "photon.komoot.io":
            return httpx.Response(200, json={"features": [] if q.get("q") == "Nowhere" else PHOTON})
        if host == "router.project-osrm.org":
            return self.osrm(path)
        if host == "routing.openstreetmap.de":
            walking = "foot" in path
            if ("walk" if walking else "bicycle") in self.fail:
                return httpx.Response(400, json={"code": "NoRoute"})
            return self.osrm(path, kmh=5 if walking else 15)
        if host.endswith("googleapis.com"):
            return self.google(request, path, q)
        if host == "api.rainviewer.com":
            if "radar" in self.fail:
                return httpx.Response(503)
            frames = [
                {"time": NOW - 1200, "path": "/v2/radar/old"},
                {"time": NOW - 600, "path": "/v2/radar/new"},
            ]
            return httpx.Response(
                200, json={"host": "https://tiles.example", "radar": {"past": frames}}
            )
        raise AssertionError(f"unexpected call: {request.url}")

    def open_meteo(self, q: dict) -> httpx.Response:
        if "daily" in q:
            day = {v: [5, 6] for v in q["daily"].split(",")} | {"time": [BASE, BASE + 86400]}
            day |= {"weather_code": [45, 95], "precipitation_probability_max": [10, 80]}
            day |= {"cloud_cover_mean": [10, 90]}
            return httpx.Response(200, json={"timezone": "Europe/Paris", "daily": day})
        if q.get("timezone") == "auto":
            return httpx.Response(200, json={"timezone": "Europe/Paris"})
        if "open_meteo" in self.fail:
            return httpx.Response(500, json={"reason": "down"})
        times = [BASE + (h - 3) * HOUR for h in range(36)]
        if "models" not in q:  # the best-blend details
            detail = {"time": times, "is_day": [1] * 36, "relative_humidity_2m": [60] * 36}
            places = [{"hourly": detail} for _ in q["latitude"].split(",")]
            return httpx.Response(200, json=places if len(places) > 1 else places[0])
        models = q["models"].split(",")
        places = []
        for _ in q["latitude"].split(","):
            hourly: dict = {"time": times}
            for m in models:
                rain = (self.rain.get(m) or []) + [0] * 36
                hourly |= {
                    f"temperature_2m_{m}": [20.0] * 36,
                    f"precipitation_{m}": rain[:36],
                    f"precipitation_probability_{m}": [80 if r else 5 for r in rain[:36]],
                    f"surface_pressure_{m}": [1010.0] * 36,
                    f"wind_gusts_10m_{m}": [15.0] * 36,
                    f"weather_code_{m}": [63 if r else 1 for r in rain[:36]],
                    f"cloud_cover_{m}": [90 if r else 10 for r in rain[:36]],
                    f"is_day_{m}": [1] * 36,
                }
            places.append({"hourly": hourly})
        return httpx.Response(200, json=places if len(places) > 1 else places[0])

    def osrm(self, path: str, kmh: float = 60) -> httpx.Response:
        """Straight roads at 60 km/h (or `kmh`), one step per leg plus an arrival."""
        if not self.roads:
            return httpx.Response(400, json={"code": "NoRoute", "message": "Impossible route"})
        stops = [[float(v) for v in p.split(",")] for p in path.split("/")[-1].split(";")]
        legs = []
        for a, b in pairwise(stops):
            line = [
                [a[0] + (b[0] - a[0]) * k / 20, a[1] + (b[1] - a[1]) * k / 20] for k in range(21)
            ]
            metres = distance_km(a[1], a[0], b[1], b[0]) * 1000
            legs.append(
                {
                    "steps": [
                        {
                            "geometry": {"coordinates": line},
                            "duration": metres / 1000 * 3600 / kmh,
                            "distance": metres,
                            "name": "Main Road",
                            "maneuver": {"type": "turn", "modifier": "left"},
                        },
                        {
                            "geometry": {"coordinates": [b, b]},
                            "duration": 0,
                            "distance": 0,
                            "name": "",
                            "maneuver": {"type": "arrive"},
                        },
                    ]
                }
            )
        return httpx.Response(200, json={"routes": [{"legs": legs}]})

    def google(self, request: httpx.Request, path: str, q: dict) -> httpx.Response:
        if "google" in self.fail:
            return httpx.Response(403, json={"error": {"message": "API key not valid."}})
        assert request.headers.get("X-Goog-Api-Key") == "g-key" or q.get("key") == "g-key"
        if path.endswith("forecast/minutes:lookup") and "minutes" in self.fail:
            return httpx.Response(400, json={"error": {"message": "unsupported region"}})
        if "/mapTiles/" in path:
            return httpx.Response(200, content=b"png")
        if path.endswith("v2:computeRoutes"):
            return self.google_route(request)
        for end, answer in GOOGLE.items():
            if path.endswith(end):
                return httpx.Response(200, json=answer)
        raise AssertionError(f"unexpected Google call: {path}")

    def google_route(self, request: httpx.Request) -> httpx.Response:
        """By car the second half is jammed and the trip runs 4 minutes late; walking is
        the same road with no traffic; cycling finds nothing."""
        body = json.loads(request.content)
        self.route_asks.append(body)
        if body["travelMode"] == "BICYCLE":
            return httpx.Response(200, json={})
        route = dict(GOOGLE["v2:computeRoutes"]["routes"][0])
        if body["travelMode"] == "DRIVE":
            route |= {
                "duration": "1200s",
                "staticDuration": "960s",
                "warnings": ["This route has tolls."],
                "polyline": {"geoJsonLinestring": {"coordinates": [[2.35, 48.85], [2.35, 48.9], [2.45, 48.9]]}},
                "travelAdvisory": {"speedReadingIntervals": [
                    {"endPolylinePointIndex": 1, "speed": "NORMAL"},
                    {"startPolylinePointIndex": 1, "endPolylinePointIndex": 2, "speed": "TRAFFIC_JAM"},
                ]},
            }  # fmt: skip
        return httpx.Response(200, json={"routes": [route]})

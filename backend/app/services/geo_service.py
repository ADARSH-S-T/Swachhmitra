import math
from ..models import Area

EARTH_RADIUS_METERS = 6_371_000.0


def validate_coordinates(raw_lat, raw_lng) -> tuple[float, float]:
    """Validate and parse latitude and longitude values."""
    try:
        lat = float(raw_lat)
        lng = float(raw_lng)
    except (TypeError, ValueError):
        raise ValueError("Valid numeric latitude and longitude are required.")

    if math.isnan(lat) or math.isinf(lat) or math.isnan(lng) or math.isinf(lng):
        raise ValueError("Latitude and longitude must be finite numbers.")
    if not (-90.0 <= lat <= 90.0):
        raise ValueError("Latitude must be between -90 and 90 degrees.")
    if not (-180.0 <= lng <= 180.0):
        raise ValueError("Longitude must be between -180 and 180 degrees.")

    return lat, lng


def haversine_distance_meters(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Calculate great-circle distance between two coordinates in meters."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return EARTH_RADIUS_METERS * c


def point_in_polygon(lat: float, lng: float, ring: list) -> bool:
    """Ray-casting point-in-polygon check for GeoJSON [lng, lat] coordinate rings."""
    if not ring or len(ring) < 3:
        return False
    inside = False
    x, y = lng, lat
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        intersects = ((yi > y) != (yj > y)) and (
            x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi
        )
        if intersects:
            inside = not inside
        j = i
    return inside


def is_point_in_area(lat: float, lng: float, area: Area) -> bool:
    """Check whether a coordinate lies within an Area's defined boundary."""
    if area.boundary_type == "circle":
        if area.center_lat is None or area.center_lng is None or area.radius_meters is None:
            return False
        dist = haversine_distance_meters(lat, lng, area.center_lat, area.center_lng)
        return dist <= area.radius_meters

    if area.boundary_type == "polygon":
        geojson = area.get_geojson()
        if not isinstance(geojson, dict):
            return False
        coords = geojson.get("coordinates")
        geom_type = geojson.get("type")
        if geom_type == "Polygon" and isinstance(coords, list) and coords:
            # Check outer ring; exclude holes if present
            if not point_in_polygon(lat, lng, coords[0]):
                return False
            for hole in coords[1:]:
                if point_in_polygon(lat, lng, hole):
                    return False
            return True
    return False


def match_area_for_coordinates(lat: float, lng: float) -> Area | None:
    """Find the first matching configured Area containing the coordinates."""
    areas = Area.query.order_by(Area.id.asc()).all()
    for area in areas:
        if is_point_in_area(lat, lng, area):
            return area
    return None

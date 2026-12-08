import { useEffect, useState } from "react";
import { MapContainer, Marker, TileLayer, useMap, useMapEvents } from "react-leaflet";
import "../utils/leafletIcons";

// Viewport center only when no marker has been placed yet; never submitted as coordinates.
const VIEWPORT_DEFAULT_CENTER = [12.9716, 77.5946];

function RecenterMap({ position }) {
  const map = useMap();
  useEffect(() => {
    if (
      position &&
      typeof position.lat === "number" &&
      typeof position.lng === "number" &&
      !Number.isNaN(position.lat) &&
      !Number.isNaN(position.lng)
    ) {
      map.setView([position.lat, position.lng], Math.max(map.getZoom(), 16));
    }
  }, [position, map]);
  return null;
}

function ClickAndDragMarker({ position, onSelect }) {
  useMapEvents({
    click(event) {
      onSelect({ lat: event.latlng.lat, lng: event.latlng.lng });
    },
  });

  if (!position) return null;

  return (
    <Marker
      position={[position.lat, position.lng]}
      draggable
      eventHandlers={{
        dragend(event) {
          const latlng = event.target.getLatLng();
          onSelect({ lat: latlng.lat, lng: latlng.lng });
        },
      }}
    />
  );
}

function isValidCoordPair(lat, lng) {
  return (
    typeof lat === "number" &&
    typeof lng === "number" &&
    Number.isFinite(lat) &&
    Number.isFinite(lng) &&
    lat >= -90 &&
    lat <= 90 &&
    lng >= -180 &&
    lng <= 180
  );
}

export default function LocationPickerMap({ position, onSelectManual }) {
  const [addressQuery, setAddressQuery] = useState(position?.manual_address || "");
  const [searching, setSearching] = useState(false);
  const [searchMessage, setSearchMessage] = useState("");
  const [searchError, setSearchError] = useState("");

  const [latText, setLatText] = useState(
    position && isValidCoordPair(position.lat, position.lng) ? String(position.lat) : ""
  );
  const [lngText, setLngText] = useState(
    position && isValidCoordPair(position.lat, position.lng) ? String(position.lng) : ""
  );

  useEffect(() => {
    if (position && isValidCoordPair(position.lat, position.lng)) {
      setLatText(String(position.lat));
      setLngText(String(position.lng));
    }
  }, [position?.lat, position?.lng]);

  const handleMapSelect = (coords) => {
    setSearchError("");
    const lat = Number(coords.lat.toFixed(6));
    const lng = Number(coords.lng.toFixed(6));
    setLatText(String(lat));
    setLngText(String(lng));
    onSelectManual({
      lat,
      lng,
      location_source: "manual_map",
      gps_accuracy_meters: null,
      manual_address: addressQuery.trim() || null,
      client_captured_at: new Date().toISOString(),
    });
  };

  const handleManualCoordChange = (field, rawValue) => {
    setSearchError("");
    const nextLatStr = field === "lat" ? rawValue : latText;
    const nextLngStr = field === "lng" ? rawValue : lngText;
    if (field === "lat") setLatText(rawValue);
    else setLngText(rawValue);

    const parsedLat = nextLatStr.trim() === "" ? NaN : Number(nextLatStr);
    const parsedLng = nextLngStr.trim() === "" ? NaN : Number(nextLngStr);

    if (isValidCoordPair(parsedLat, parsedLng)) {
      onSelectManual({
        lat: Number(parsedLat.toFixed(6)),
        lng: Number(parsedLng.toFixed(6)),
        location_source: "manual_coordinates",
        gps_accuracy_meters: null,
        manual_address: addressQuery.trim() || null,
        client_captured_at: new Date().toISOString(),
      });
    } else {
      onSelectManual(null);
    }
  };

  const handleAddressSearch = async () => {
    const query = addressQuery.trim();
    if (!query) {
      setSearchError("Enter a street name, landmark, or area to search.");
      return;
    }
    setSearching(true);
    setSearchError("");
    setSearchMessage("");
    try {
      const resp = await fetch(
        `https://nominatim.openstreetmap.org/search?format=json&limit=1&q=${encodeURIComponent(
          query
        )}`,
        { headers: { Accept: "application/json" } }
      );
      if (!resp.ok) {
        throw new Error(`Address lookup unavailable (status ${resp.status}).`);
      }
      const results = await resp.json();
      if (!Array.isArray(results) || results.length === 0) {
        setSearchError(
          "No matching address found. Please click directly on the map or enter coordinates manually."
        );
        return;
      }
      const best = results[0];
      const lat = Number(Number(best.lat).toFixed(6));
      const lng = Number(Number(best.lon).toFixed(6));
      if (!isValidCoordPair(lat, lng)) {
        setSearchError("Address lookup returned invalid coordinates. Click the map instead.");
        return;
      }
      setLatText(String(lat));
      setLngText(String(lng));
      const resolvedLabel = best.display_name ? best.display_name.slice(0, 255) : query;
      setAddressQuery(resolvedLabel);
      setSearchMessage("Address matched. Drag the pin on the map if needed to refine the exact bin spot.");
      onSelectManual({
        lat,
        lng,
        location_source: "manual_address",
        gps_accuracy_meters: null,
        manual_address: resolvedLabel,
        client_captured_at: new Date().toISOString(),
      });
    } catch {
      setSearchError(
        "Address lookup could not be reached. Click anywhere on the map or enter coordinates below."
      );
    } finally {
      setSearching(false);
    }
  };

  const validMarker =
    position && isValidCoordPair(position.lat, position.lng) ? position : null;
  const mapCenter = validMarker ? [validMarker.lat, validMarker.lng] : VIEWPORT_DEFAULT_CENTER;

  return (
    <div className="location-picker">
      <div className="search-row" style={{ marginBottom: "0.25rem" }}>
        <label htmlFor="manual-address-input" className="sr-only">
          Address or landmark search
        </label>
        <input
          id="manual-address-input"
          type="text"
          placeholder="Search street, landmark, or neighborhood (optional)"
          value={addressQuery}
          onChange={(e) => setAddressQuery(e.target.value)}
        />
        <button
          type="button"
          className="btn btn-secondary"
          onClick={handleAddressSearch}
          disabled={searching}
        >
          {searching ? "Searching..." : "Find Address"}
        </button>
      </div>

      {searchMessage && (
        <div className="alert-info small-text" role="status">
          {searchMessage}
        </div>
      )}
      {searchError && (
        <div className="alert-warning small-text" role="alert">
          {searchError}
        </div>
      )}

      <p className="small-text muted" style={{ margin: 0 }}>
        Click anywhere on the map to place the pin, drag the pin to adjust, or type exact
        coordinates below.
      </p>

      <div className="map-box">
        <MapContainer center={mapCenter} zoom={validMarker ? 16 : 13} className="leaflet-container-picker">
          <TileLayer
            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
            url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
          />
          <RecenterMap position={validMarker} />
          <ClickAndDragMarker position={validMarker} onSelect={handleMapSelect} />
        </MapContainer>
      </div>

      <div className="coord-inputs">
        <div className="field">
          <label htmlFor="report-lat">Manual Latitude (-90 to 90)</label>
          <input
            id="report-lat"
            type="number"
            step="any"
            min="-90"
            max="90"
            placeholder="e.g. 12.971600"
            value={latText}
            onChange={(e) => handleManualCoordChange("lat", e.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor="report-lng">Manual Longitude (-180 to 180)</label>
          <input
            id="report-lng"
            type="number"
            step="any"
            min="-180"
            max="180"
            placeholder="e.g. 77.594600"
            value={lngText}
            onChange={(e) => handleManualCoordChange("lng", e.target.value)}
          />
        </div>
      </div>
    </div>
  );
}

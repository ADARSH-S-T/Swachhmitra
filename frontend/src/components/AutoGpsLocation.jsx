import { useCallback, useEffect, useRef, useState } from "react";
import LocationPickerMap from "./LocationPickerMap";

const POOR_ACCURACY_THRESHOLD_METERS = 150;

const LOCATION_SOURCE_LABELS = {
  gps: "Device GPS",
  manual_map: "Manual (Map Pin)",
  manual_address: "Manual (Address Lookup)",
  manual_coordinates: "Manual (Coordinates)",
};

export default function AutoGpsLocation({ position, onChange, onStatusChange }) {
  const [status, setStatus] = useState("acquiring"); // acquiring | acquired | poor_accuracy | manual | error
  const [message, setMessage] = useState(
    "Requesting device location permission to route this report to the correct Local Authority..."
  );
  const [showManualPicker, setShowManualPicker] = useState(false);
  const hasRequestedRef = useRef(false);

  const acquireLocation = useCallback(() => {
    setShowManualPicker(false);
    onChange(null);

    if (
      typeof window !== "undefined" &&
      !window.isSecureContext &&
      window.location.hostname !== "localhost" &&
      window.location.hostname !== "127.0.0.1"
    ) {
      const msg =
        "Automatic browser GPS requires HTTPS (or localhost). Select the location manually on the map or enter coordinates below.";
      setStatus("error");
      setMessage(msg);
      setShowManualPicker(true);
      onStatusChange?.("unavailable", msg);
      return;
    }

    if (typeof navigator === "undefined" || !navigator.geolocation) {
      const msg =
        "GPS geolocation is not supported by this browser or device. Use the map or address search below to select the location manually.";
      setStatus("error");
      setMessage(msg);
      setShowManualPicker(true);
      onStatusChange?.("unavailable", msg);
      return;
    }

    setStatus("acquiring");
    setMessage("Acquiring GPS coordinates from your device...");
    onStatusChange?.("acquiring", "");

    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const accuracy =
          typeof pos.coords.accuracy === "number" && Number.isFinite(pos.coords.accuracy)
            ? Math.round(pos.coords.accuracy)
            : null;
        const coords = {
          lat: Number(pos.coords.latitude.toFixed(6)),
          lng: Number(pos.coords.longitude.toFixed(6)),
          location_source: "gps",
          gps_accuracy_meters: accuracy,
          manual_address: null,
          client_captured_at: new Date().toISOString(),
        };
        onChange(coords);

        if (accuracy !== null && accuracy > POOR_ACCURACY_THRESHOLD_METERS) {
          const warnMsg = `GPS location acquired, but accuracy is low (±${accuracy} m). You can retry GPS outdoors or refine the pin manually on the map.`;
          setStatus("poor_accuracy");
          setMessage(warnMsg);
          onStatusChange?.("acquired", warnMsg);
        } else {
          setStatus("acquired");
          setMessage("GPS coordinates acquired from your device.");
          onStatusChange?.("acquired", "");
        }
      },
      (err) => {
        let msg =
          "Unable to acquire GPS location. You can retry GPS or select the location manually below.";
        let stateCode = "unavailable";
        if (err.code === err.PERMISSION_DENIED) {
          stateCode = "denied";
          msg =
            "Location permission was denied. Allow location access in your browser and click Retry GPS, or choose the location manually on the map below.";
        } else if (err.code === err.POSITION_UNAVAILABLE) {
          msg =
            "GPS position is currently unavailable. Turn on device Location services and retry, or select the location manually below.";
        } else if (err.code === err.TIMEOUT) {
          msg =
            "GPS request timed out. Move near an open window and click Retry GPS, or select the location manually below.";
        }
        setStatus("error");
        setMessage(msg);
        setShowManualPicker(true);
        onChange(null);
        onStatusChange?.(stateCode, msg);
      },
      { enableHighAccuracy: true, timeout: 12000, maximumAge: 0 }
    );
  }, [onChange, onStatusChange]);

  useEffect(() => {
    if (hasRequestedRef.current) return;
    hasRequestedRef.current = true;
    acquireLocation();
  }, [acquireLocation]);

  const handleManualSelect = useCallback(
    (manualCoords) => {
      if (!manualCoords) {
        onChange(null);
        setStatus("manual");
        setMessage("Click on the map, search an address, or enter valid latitude & longitude.");
        onStatusChange?.("manual_pending", "Waiting for valid manual coordinates.");
        return;
      }
      onChange(manualCoords);
      setStatus("manual");
      setMessage(
        `Manual location selected (${LOCATION_SOURCE_LABELS[manualCoords.location_source] || "Manual"}).`
      );
      onStatusChange?.("manual", "");
    },
    [onChange, onStatusChange]
  );

  const openManualFallback = () => {
    setShowManualPicker(true);
    if (!position) {
      setStatus("manual");
      setMessage("Select the waste location manually on the map or search by address.");
      onStatusChange?.("manual_pending", "Waiting for valid manual coordinates.");
    }
  };

  const hasValidCoords =
    position &&
    typeof position.lat === "number" &&
    typeof position.lng === "number" &&
    Number.isFinite(position.lat) &&
    Number.isFinite(position.lng);

  const osmUrl = hasValidCoords
    ? `https://www.openstreetmap.org/?mlat=${position.lat}&mlon=${position.lng}#map=17/${position.lat}/${position.lng}`
    : null;

  return (
    <div className="field">
      <div className="gps-header">
        <label>2. Incident Location (GPS or Manual Fallback)</label>
        <div className="photo-action-row">
          <button
            type="button"
            className="btn btn-secondary btn-small"
            onClick={acquireLocation}
            disabled={status === "acquiring"}
          >
            {status === "acquiring" ? "Acquiring GPS..." : "Use / Retry Device GPS"}
          </button>
          <button
            type="button"
            className="btn btn-secondary btn-small"
            onClick={() => (showManualPicker ? setShowManualPicker(false) : openManualFallback())}
          >
            {showManualPicker ? "Hide Map Picker" : "Select Manually on Map"}
          </button>
        </div>
      </div>

      <p className="small-text muted" style={{ margin: 0 }}>
        Location is required to match your report to the responsible Local Authority service area,
        guide collection staff, and check for active duplicates within 20 m.
      </p>

      {status === "acquiring" && (
        <div className="alert-info" role="status">
          {message}
        </div>
      )}

      {status === "error" && (
        <div className="alert-error" role="alert">
          {message}
        </div>
      )}

      {status === "poor_accuracy" && (
        <div className="alert-warning" role="status">
          {message}
        </div>
      )}

      {status === "manual" && !hasValidCoords && (
        <div className="alert-info" role="status">
          {message}
        </div>
      )}

      {hasValidCoords && (
        <div className="gps-readonly-box" role="status">
          <div className="gps-coords-grid">
            <div>
              <span className="muted small-text">Latitude</span>
              <div className="coord-value">{position.lat.toFixed(6)}</div>
            </div>
            <div>
              <span className="muted small-text">Longitude</span>
              <div className="coord-value">{position.lng.toFixed(6)}</div>
            </div>
            <div>
              <span className="muted small-text">Location Source</span>
              <div className="coord-value">
                {LOCATION_SOURCE_LABELS[position.location_source] || "Manual"}
              </div>
            </div>
            {position.gps_accuracy_meters !== null && position.gps_accuracy_meters !== undefined && (
              <div>
                <span className="muted small-text">GPS Accuracy</span>
                <div className="coord-value">±{position.gps_accuracy_meters} m</div>
              </div>
            )}
          </div>
          {position.manual_address && (
            <p className="small-text" style={{ margin: "0.4rem 0 0" }}>
              <strong>Selected Address:</strong> {position.manual_address}
            </p>
          )}
          <div className="nav-links-row" style={{ marginTop: "0.45rem" }}>
            {osmUrl && (
              <a href={osmUrl} target="_blank" rel="noreferrer" className="small-text">
                Verify Pin on OpenStreetMap ↗
              </a>
            )}
          </div>
          <p className="muted small-text" style={{ margin: "0.35rem 0 0" }}>
            {position.location_source === "gps"
              ? "Device GPS coordinates captured for service-area routing and duplicate detection."
              : "Manually selected coordinates recorded and labeled as manual."}
          </p>
        </div>
      )}

      {showManualPicker && (
        <div className="card-sub" style={{ marginTop: "0.5rem" }}>
          <LocationPickerMap position={position} onSelectManual={handleManualSelect} />
        </div>
      )}
    </div>
  );
}

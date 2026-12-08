import { useEffect } from "react";
import { MapContainer, Marker, Popup, TileLayer, useMap } from "react-leaflet";
import { mediaUrl } from "../api/client";
import StatusBadge from "./StatusBadge";
import { formatLocalDateTime } from "../utils/dateTime";
import "../utils/leafletIcons";

const FALLBACK_CENTER = [12.9716, 77.5946];

function FitToReports({ reports, selectedReport }) {
  const map = useMap();

  useEffect(() => {
    if (selectedReport) {
      map.setView([selectedReport.latitude, selectedReport.longitude], Math.max(map.getZoom(), 15));
      return;
    }
    if (reports.length === 1) {
      map.setView([reports[0].latitude, reports[0].longitude], 15);
    } else if (reports.length > 1) {
      const bounds = reports.map((r) => [r.latitude, r.longitude]);
      map.fitBounds(bounds, { padding: [36, 36], maxZoom: 15 });
    }
  }, [reports, selectedReport, map]);

  return null;
}

export default function ReportsMap({ reports, selectedReport, onSelect }) {
  const initialCenter = reports.length
    ? [reports[0].latitude, reports[0].longitude]
    : FALLBACK_CENTER;

  return (
    <div className="map-box">
      <MapContainer center={initialCenter} zoom={12} className="leaflet-container-dashboard">
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        />
        <FitToReports reports={reports} selectedReport={selectedReport} />
        {reports.map((report) => (
          <Marker
            key={report.id}
            position={[report.latitude, report.longitude]}
            eventHandlers={{
              click: () => onSelect?.(report),
            }}
          >
            <Popup>
              <div className="map-popup">
                <strong>{report.public_id}</strong>
                <div>
                  <StatusBadge status={report.status} />
                </div>
                {report.image_url && (
                  <img
                    src={mediaUrl(report.image_url)}
                    alt={`Report ${report.public_id}`}
                    className="popup-thumb"
                  />
                )}
                <p className="small-text">
                  {report.area_name || "Unassigned Area"}
                  <br />
                  {formatLocalDateTime(report.created_at, "")}
                </p>
                {report.description && <p className="small-text">{report.description}</p>}
              </div>
            </Popup>
          </Marker>
        ))}
      </MapContainer>
    </div>
  );
}

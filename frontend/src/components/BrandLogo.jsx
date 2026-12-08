export default function BrandLogo({ compact = false, light = false }) {
  return (
    <div className={`brand-lockup ${light ? "brand-light" : ""}`}>
      <span className="brand-mark" aria-hidden="true">
        <svg viewBox="0 0 36 36" width="32" height="32" fill="none">
          <rect
            x="2"
            y="2"
            width="32"
            height="32"
            rx="8"
            fill={light ? "#ffffff" : "#14532d"}
            fillOpacity={light ? "0.14" : "1"}
            stroke={light ? "rgba(255,255,255,0.45)" : "#14532d"}
            strokeWidth="1.5"
          />
          <path
            d="M11 23.5C11 16.5 16.2 11.2 24.5 10.5C24.2 18.6 19.6 24 12.6 24.5"
            stroke="#ffffff"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <path
            d="M11 25.5L17.5 18.5"
            stroke="#e09f3e"
            strokeWidth="2"
            strokeLinecap="round"
          />
          <circle cx="24.5" cy="24" r="2.2" fill="#e09f3e" />
        </svg>
      </span>
      <span className="brand-text-group">
        <span className="brand-title">SwachhMitra</span>
        {!compact && (
          <span className="brand-subtitle">Urban Cleanliness &amp; Waste Management Portal</span>
        )}
      </span>
    </div>
  );
}

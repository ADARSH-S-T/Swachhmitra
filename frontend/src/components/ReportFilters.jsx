export default function ReportFilters({ filters, options, onChange, onReset }) {
  const handleField = (key, value) => {
    onChange({ ...filters, [key]: value });
  };

  return (
    <div className="filters-bar" role="region" aria-label="Report filters">
      <div className="field">
        <label htmlFor="filter-search">Search ID / Notes</label>
        <input
          id="filter-search"
          type="text"
          placeholder="WR-... or keyword"
          value={filters.search}
          onChange={(e) => handleField("search", e.target.value)}
        />
      </div>

      <div className="field">
        <label htmlFor="filter-status">Status</label>
        <select
          id="filter-status"
          value={filters.status}
          onChange={(e) => handleField("status", e.target.value)}
        >
          <option value="">All statuses</option>
          {(options.statuses || []).map((st) => (
            <option key={st} value={st}>
              {st.replace(/_/g, " ")}
            </option>
          ))}
        </select>
      </div>

      <div className="field">
        <label htmlFor="filter-area">Area</label>
        <select
          id="filter-area"
          value={filters.area_id}
          onChange={(e) => handleField("area_id", e.target.value)}
        >
          <option value="">All areas</option>
          {(options.areas || []).map((area) => (
            <option key={area.id} value={String(area.id)}>
              {area.name}
            </option>
          ))}
        </select>
      </div>

      <div className="field">
        <label htmlFor="filter-suboffice">Sub-Office</label>
        <select
          id="filter-suboffice"
          value={filters.sub_office_id}
          onChange={(e) => handleField("sub_office_id", e.target.value)}
        >
          <option value="">All sub-offices</option>
          {(options.sub_offices || []).map((so) => (
            <option key={so.id} value={String(so.id)}>
              {so.name}
            </option>
          ))}
        </select>
      </div>

      <div className="field">
        <label htmlFor="filter-from">From Date</label>
        <input
          id="filter-from"
          type="date"
          value={filters.date_from}
          onChange={(e) => handleField("date_from", e.target.value)}
        />
      </div>

      <div className="field">
        <label htmlFor="filter-to">To Date</label>
        <input
          id="filter-to"
          type="date"
          value={filters.date_to}
          onChange={(e) => handleField("date_to", e.target.value)}
        />
      </div>

      <div className="filter-actions">
        <button type="button" className="btn btn-secondary" onClick={onReset}>
          Reset
        </button>
      </div>
    </div>
  );
}

"""Development seed script for initial sub-offices, accounts, and sample areas.

Run manually during development:
    python -m app.seed
"""

from . import create_app
from .extensions import db
from .models import Area, SubOffice, User


def seed_development_data() -> None:
    """Create sample development accounts and areas if they do not already exist."""
    north_office = SubOffice.query.filter_by(code="SO-NORTH").first()
    if not north_office:
        north_office = SubOffice(
            name="North Zone Sanitation Sub-Office",
            code="SO-NORTH",
            contact_email="north.sanitation@example.local",
            contact_phone="555-0101",
            address="100 North Civic Way",
        )
        db.session.add(north_office)

    south_office = SubOffice.query.filter_by(code="SO-SOUTH").first()
    if not south_office:
        south_office = SubOffice(
            name="South Zone Sanitation Sub-Office",
            code="SO-SOUTH",
            contact_email="south.sanitation@example.local",
            contact_phone="555-0102",
            address="200 South Market Road",
        )
        db.session.add(south_office)

    db.session.flush()

    sample_users = [
        {
            "name": "System Administrator (Dev)",
            "email": "admin@example.local",
            "password": "AdminPass!123",
            "role": "admin",
            "is_super_admin": True,
            "sub_office_id": None,
            "phone": "555-0100",
        },
        {
            "name": "North Sub-Office Manager (Dev)",
            "email": "north.manager@example.local",
            "password": "ManagerPass!123",
            "role": "sub_office",
            "is_super_admin": False,
            "sub_office_id": north_office.id,
            "phone": "555-0111",
        },
        {
            "name": "South Sub-Office Manager (Dev)",
            "email": "south.manager@example.local",
            "password": "ManagerPass!123",
            "role": "sub_office",
            "is_super_admin": False,
            "sub_office_id": south_office.id,
            "phone": "555-0112",
        },
        {
            "name": "Collector Alex (North Dev)",
            "email": "collector.north@example.local",
            "password": "CollectorPass!123",
            "role": "collector",
            "is_super_admin": False,
            "sub_office_id": north_office.id,
            "phone": "555-0121",
        },
        {
            "name": "Collector Sam (South Dev)",
            "email": "collector.south@example.local",
            "password": "CollectorPass!123",
            "role": "collector",
            "is_super_admin": False,
            "sub_office_id": south_office.id,
            "phone": "555-0122",
        },
        {
            "name": "Citizen Maya (Dev)",
            "email": "citizen@example.local",
            "password": "CitizenPass!123",
            "role": "citizen",
            "is_super_admin": False,
            "sub_office_id": None,
            "phone": "555-0130",
        },
    ]

    for entry in sample_users:
        existing = User.query.filter_by(email=entry["email"]).first()
        if not existing:
            user = User(
                name=entry["name"],
                email=entry["email"],
                role=entry["role"],
                is_super_admin=entry["is_super_admin"],
                sub_office_id=entry["sub_office_id"],
                phone=entry["phone"],
            )
            user.set_password(entry["password"])
            db.session.add(user)
        elif entry["is_super_admin"] and not existing.is_super_admin:
            existing.is_super_admin = True

    sample_areas = [
        {
            "name": "Central Plaza Ward (Sample)",
            "description": "Development sample area around Central Plaza",
            "boundary_type": "circle",
            "center_lat": 12.9716,
            "center_lng": 77.5946,
            "radius_meters": 2500.0,
            "sub_office_id": north_office.id,
        },
        {
            "name": "South Market District (Sample)",
            "description": "Development sample area covering South Market",
            "boundary_type": "circle",
            "center_lat": 12.9352,
            "center_lng": 77.6245,
            "radius_meters": 2500.0,
            "sub_office_id": south_office.id,
        },
    ]

    for area_data in sample_areas:
        if not Area.query.filter_by(name=area_data["name"]).first():
            db.session.add(Area(**area_data))

    db.session.commit()
    print("Development seed data initialized.")


if __name__ == "__main__":
    app = create_app()
    with app.app_context():
        seed_development_data()

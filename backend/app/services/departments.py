from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError
from app.models import Department, User
from app.schemas.department import DepartmentCreate


def create_department(db: Session, admin: User, data: DepartmentCreate) -> Department:
    exists = db.scalar(
        select(Department).where(
            Department.organization_id == admin.organization_id, Department.name == data.name
        )
    )

    if exists:
        raise ConflictError("A Department with this name already exists")

    department = Department(organization_id=admin.organization_id, name=data.name)
    db.add(department)
    db.commit()
    db.refresh(department)
    return department


def list_departmets(db: Session, current: User) -> list[Department]:
    stmt = (
        select(Department)
        .where(Department.organization_id == current.organization_id)
        .order_by(Department.name)
    )

    return list(db.scalars(stmt))

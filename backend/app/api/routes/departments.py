from fastapi import APIRouter, status

from app.api.deps import CurrentUser, DbSession, OrgAdmin
from app.models import Department
from app.schemas.department import DepartmentCreate, DepartmentRead
from app.services import departments as departments_service

router = APIRouter(prefix="/departments", tags=["departments"])


@router.post("", response_model=DepartmentRead, status_code=status.HTTP_201_CREATED)
def create_department(data: DepartmentCreate, admin: OrgAdmin, db: DbSession) -> Department:
    return departments_service.create_department(db, admin, data)


@router.get("", response_model=list[DepartmentRead])
def list_departments(user: CurrentUser, db: DbSession) -> list[Department]:
    return departments_service.list_departmets(db, user)

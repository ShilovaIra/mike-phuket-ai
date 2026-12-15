from __future__ import annotations

from datetime import date, datetime
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr

from admin_api.deps import require_crm_user
from admin_api.passwords import verify_password
from admin_api.tokens import create_crm_access_token
from db.store import CrmDeal, CrmPackage, CrmUser, SessionStore

router = APIRouter()


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


SOURCES = [
    "Холодный поиск",
    "Instagram",
    "Telegram",
    "TikTok",
    "Сайт",
    "Mike AI",
    "Рекомендация",
    "Входящая заявка",
    "Личная встреча",
    "Existing partner",
    "Другое",
]

OPEN_STAGES = {
    "Новый лид",
    "Связались",
    "Есть интерес",
    "Переговоры",
    "Отправлено предложение",
    "Договор",
}

ACTIVITY_KINDS = {"note", "call", "meeting", "message", "proposal"}


class DealIn(BaseModel):
    company_name: str
    contact_name: str
    description: str = ""
    site: str = ""
    phone: str = ""
    whatsapp: str = ""
    telegram: str = ""
    category: str = ""
    source: str = ""
    email: str = ""
    instagram: str = ""
    address: str = ""
    job_title: str = ""
    language: str = ""
    potential_amount: Optional[int] = None


LOSS_REASONS = {
    "Дорого",
    "Неинтересно",
    "Нет бюджета",
    "Уже используют другую рекламу",
    "Не видят ценности",
    "Не удалось связаться",
    "Другое",
}


class DealPatch(BaseModel):
    owner_email: Optional[EmailStr] = None
    stage: Optional[str] = None
    package_id: Optional[UUID] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    final_price: Optional[int] = None
    loss_reason: Optional[str] = None
    potential_amount: Optional[int] = None


class TaskIn(BaseModel):
    title: str
    due_at: str


class ActivityIn(BaseModel):
    kind: str
    body: str = ""


class UserIn(BaseModel):
    email: EmailStr
    password: str
    role: str


def _deal_payload(deal: CrmDeal) -> dict:
    return {
        "id": str(deal.id),
        "company_name": deal.company_name,
        "contact_name": deal.contact_name,
        "stage": deal.stage,
        "owner_email": deal.owner_email,
        "payment_status": deal.payment_status,
        "currency": deal.currency,
        "regular_price": deal.regular_price,
        "discount": deal.discount,
        "final_price": deal.final_price,
        "start_date": deal.start_date,
        "end_date": deal.end_date,
        "loss_reason": deal.loss_reason,
        "category": deal.category,
        "source": deal.source,
        "phone": deal.phone,
        "email": deal.email,
        "site": deal.site,
        "description": deal.description,
        "instagram": deal.instagram,
        "address": deal.address,
        "job_title": deal.job_title,
        "language": deal.language,
        "advertiser_id": deal.advertiser_id,
        "next_contact_at": deal.next_contact_at,
    }


def _package_payload(package: CrmPackage) -> dict:
    return {
        "id": str(package.id),
        "name": package.name,
        "regular_price": package.regular_price,
    }


def _store(request: Request) -> SessionStore:
    return request.app.state.store


@router.post("/api/crm/login", response_model=LoginResponse)
async def login(request: Request, body: LoginRequest) -> LoginResponse:
    user = await _store(request).get_crm_user_by_email(body.email)
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Неверный email или пароль")
    token = create_crm_access_token(user_id=user.id, email=user.email, role=user.role)
    return LoginResponse(access_token=token)


@router.get("/api/crm/me")
async def me(user: CrmUser = Depends(require_crm_user)) -> dict:
    return {"email": user.email, "role": user.role}


@router.post("/api/crm/deals", status_code=201)
async def create_deal(
    request: Request,
    body: DealIn,
    user: CrmUser = Depends(require_crm_user),
) -> dict:
    deal = await _store(request).create_crm_deal(
        owner_id=user.id,
        company_name=body.company_name,
        contact_name=body.contact_name,
        blurb=body.description,
        site=body.site,
        phone=body.phone,
        whatsapp=body.whatsapp,
        telegram=body.telegram,
        category=body.category,
        source=body.source,
        email=body.email,
        instagram=body.instagram,
        address=body.address,
        job_title=body.job_title,
        language=body.language,
        potential_amount=body.potential_amount,
    )
    return _deal_payload(deal)


def _blank(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


@router.get("/api/crm/deals")
async def list_deals(
    request: Request,
    user: CrmUser = Depends(require_crm_user),
    q: Optional[str] = None,
    stage: Optional[str] = None,
    category: Optional[str] = None,
    source: Optional[str] = None,
    package_id: Optional[UUID] = None,
    owner_email: Optional[str] = None,
    relation: str = "all",
    next_on: Optional[date] = None,
) -> list[dict]:
    if relation not in {"all", "active", "finished"}:
        raise HTTPException(status_code=400, detail="Неизвестный фильтр")
    owner_id = None if user.role == "admin" else user.id
    deals = await _store(request).list_crm_deals(
        owner_id=owner_id,
        q=_blank(q),
        stage=_blank(stage),
        category=_blank(category),
        source=_blank(source),
        package_id=package_id,
        owner_email=None if user.role != "admin" else _blank(owner_email),
        relation=relation,
        next_on=next_on,
    )
    return [_deal_payload(deal) for deal in deals]


@router.get("/api/crm/deals/{deal_id}/tasks")
async def list_tasks(
    request: Request,
    deal_id: UUID,
    user: CrmUser = Depends(require_crm_user),
) -> list[dict]:
    store = _store(request)
    source = await store.get_crm_deal_source(deal_id)
    if source is None or (user.role != "admin" and source["owner_email"] != user.email):
        raise HTTPException(status_code=404, detail="Сделка не найдена")
    return await store.list_open_crm_tasks(deal_id)


@router.post("/api/crm/deals/{deal_id}/tasks", status_code=201)
async def add_task(
    request: Request,
    deal_id: UUID,
    body: TaskIn,
    user: CrmUser = Depends(require_crm_user),
) -> dict:
    store = _store(request)
    source = await store.get_crm_deal_source(deal_id)
    if source is None or (user.role != "admin" and source["owner_email"] != user.email):
        raise HTTPException(status_code=404, detail="Сделка не найдена")
    due_at = datetime.fromisoformat(body.due_at)
    task_id = await store.add_crm_task(deal_id, title=body.title, due_at=due_at)
    return {"id": str(task_id), "title": body.title, "due_at": body.due_at}


@router.post("/api/crm/deals/{deal_id}/advertiser", status_code=201)
async def create_deal_advertiser(
    request: Request,
    deal_id: UUID,
    user: CrmUser = Depends(require_crm_user),
) -> dict:
    store = _store(request)
    source = await store.get_crm_deal_source(deal_id)
    if source is None or (user.role != "admin" and source["owner_email"] != user.email):
        raise HTTPException(status_code=404, detail="Сделка не найдена")
    if source["stage"] != "Оплачено":
        raise HTTPException(status_code=400, detail="Рекламодателя можно создать после оплаты")
    if source["advertiser_id"] is not None:
        raise HTTPException(status_code=409, detail="Рекламодатель уже создан")
    advertiser = await store.create_advertiser(
        name=source["company_name"],
        blurb=source["blurb"] or "",
        is_active=False,
        whatsapp=source["whatsapp"] or "",
        telegram=source["telegram"] or "",
        site=source["site"] or "",
        phone=source["phone"] or "",
    )
    await store.link_crm_company_advertiser(source["company_id"], advertiser.id)
    return {"id": str(advertiser.id), "is_active": advertiser.is_active}


@router.get("/api/crm/packages")
async def list_packages(
    request: Request,
    user: CrmUser = Depends(require_crm_user),
) -> list[dict]:
    _ = user
    packages = await _store(request).list_crm_packages()
    return [_package_payload(package) for package in packages]


class PackageIn(BaseModel):
    name: str
    regular_price: Optional[int] = None


class PackagePatch(BaseModel):
    regular_price: int


@router.post("/api/crm/packages", status_code=201)
async def create_package(
    request: Request,
    body: PackageIn,
    user: CrmUser = Depends(require_crm_user),
) -> dict:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Недостаточно прав")
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Укажите название")
    if body.regular_price is not None and body.regular_price < 0:
        raise HTTPException(status_code=400, detail="Цена не может быть отрицательной")
    try:
        package = await _store(request).create_crm_package(
            name=name, regular_price=body.regular_price
        )
    except Exception as exc:
        if getattr(exc, "sqlstate", None) == "23505":
            raise HTTPException(status_code=409, detail="Такой тариф уже есть") from exc
        raise
    return _package_payload(package)


@router.patch("/api/crm/packages/{package_id}")
async def set_package_price(
    request: Request,
    package_id: UUID,
    body: PackagePatch,
    user: CrmUser = Depends(require_crm_user),
) -> dict:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Недостаточно прав")
    package = await _store(request).set_crm_package_price(
        package_id, regular_price=body.regular_price
    )
    if package is None:
        raise HTTPException(status_code=404, detail="Тариф не найден")
    return _package_payload(package)


@router.patch("/api/crm/deals/{deal_id}")
async def update_deal(
    request: Request,
    deal_id: UUID,
    body: DealPatch,
    user: CrmUser = Depends(require_crm_user),
) -> dict:
    store = _store(request)
    deals = await store.list_crm_deals(owner_id=None)
    deal = next((item for item in deals if item.id == deal_id), None)
    if deal is None or (user.role != "admin" and deal.owner_email != user.email):
        raise HTTPException(status_code=404, detail="Сделка не найдена")
    if body.owner_email is not None:
        if user.role != "admin":
            raise HTTPException(status_code=403, detail="Недостаточно прав")
        owner = await store.get_crm_user_by_email(body.owner_email)
        if owner is None:
            raise HTTPException(status_code=404, detail="Пользователь не найден")
        deal = await store.reassign_crm_deal(deal_id, owner_id=owner.id)
    if body.stage == "Оплачено":
        if (
            body.package_id is None
            or body.start_date is None
            or body.end_date is None
            or body.final_price is None
            or body.end_date <= body.start_date
        ):
            raise HTTPException(status_code=400, detail="Для оплаты нужны даты, тариф и итоговая цена")
        package = await store.get_crm_package(body.package_id)
        if package is None:
            raise HTTPException(status_code=404, detail="Тариф не найден")
        regular = package.regular_price
        discount = 0 if regular is None else max(0, regular - body.final_price)
        deal = await store.mark_crm_deal_paid(
            deal_id,
            package_id=package.id,
            regular_price=regular,
            discount=discount,
            final_price=body.final_price,
            start_date=body.start_date,
            end_date=body.end_date,
        )
    elif body.stage == "Активный рекламодатель":
        source = await store.get_crm_deal_source(deal_id)
        if source is None or source["advertiser_id"] is None:
            raise HTTPException(status_code=400, detail="Сначала создайте рекламодателя")
        await store.set_advertiser_active(source["advertiser_id"], is_active=True)
        deal = await store.set_crm_deal_stage(deal_id, "Активный рекламодатель")
    elif body.stage in OPEN_STAGES:
        deal = await store.set_crm_deal_stage(deal_id, body.stage)
    elif body.stage == "Отказ / Неактуально":
        if body.loss_reason not in LOSS_REASONS:
            raise HTTPException(status_code=400, detail="Выберите причину отказа")
        await store.cancel_crm_renewal_task(deal_id)
        deal = await store.set_crm_deal_stage(deal_id, body.stage, loss_reason=body.loss_reason)
    elif body.stage == "Связаться позже":
        if not await store.crm_deal_has_open_task(deal_id):
            raise HTTPException(status_code=400, detail="Нужна задача со сроком")
        deal = await store.set_crm_deal_stage(deal_id, body.stage)
    if body.potential_amount is not None:
        await store.set_crm_deal_potential(deal_id, body.potential_amount)
    if deal is None:
        raise HTTPException(status_code=404, detail="Сделка не найдена")
    return _deal_payload(deal)


@router.get("/api/crm/tasks")
async def list_all_tasks(
    request: Request,
    user: CrmUser = Depends(require_crm_user),
) -> list[dict]:
    owner_id = None if user.role == "admin" else user.id
    return await _store(request).list_visible_crm_tasks(owner_id=owner_id)


@router.post("/api/crm/tasks/{task_id}/done")
async def complete_task(
    request: Request,
    task_id: UUID,
    user: CrmUser = Depends(require_crm_user),
) -> dict:
    owner_id = None if user.role == "admin" else user.id
    done = await _store(request).complete_crm_task(task_id, owner_id=owner_id)
    if not done:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    return {"ok": True}


@router.get("/api/crm/deals/{deal_id}/activities")
async def list_activities(
    request: Request,
    deal_id: UUID,
    user: CrmUser = Depends(require_crm_user),
) -> list[dict]:
    store = _store(request)
    source = await store.get_crm_deal_source(deal_id)
    if source is None or (user.role != "admin" and source["owner_email"] != user.email):
        raise HTTPException(status_code=404, detail="Сделка не найдена")
    return await store.list_crm_activities(deal_id)


@router.post("/api/crm/deals/{deal_id}/activities", status_code=201)
async def add_activity(
    request: Request,
    deal_id: UUID,
    body: ActivityIn,
    user: CrmUser = Depends(require_crm_user),
) -> dict:
    if body.kind not in ACTIVITY_KINDS:
        raise HTTPException(status_code=400, detail="Неизвестный тип записи")
    store = _store(request)
    source = await store.get_crm_deal_source(deal_id)
    if source is None or (user.role != "admin" and source["owner_email"] != user.email):
        raise HTTPException(status_code=404, detail="Сделка не найдена")
    activity_id = await store.add_crm_activity(deal_id, kind=body.kind, body=body.body.strip())
    return {"id": str(activity_id), "kind": body.kind, "body": body.body.strip()}


@router.get("/api/crm/users")
async def list_users(
    request: Request,
    user: CrmUser = Depends(require_crm_user),
) -> list[dict]:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Недостаточно прав")
    return await _store(request).list_crm_user_rows()


@router.post("/api/crm/users", status_code=201)
async def create_user(
    request: Request,
    body: UserIn,
    user: CrmUser = Depends(require_crm_user),
) -> dict:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Недостаточно прав")
    if body.role not in {"admin", "manager"} or not body.password:
        raise HTTPException(status_code=400, detail="Укажите роль и пароль")
    try:
        created = await _store(request).create_crm_user(
            email=body.email, password=body.password, role=body.role
        )
    except Exception as exc:
        if getattr(exc, "sqlstate", None) == "23505":
            raise HTTPException(status_code=409, detail="Такой email уже есть") from exc
        raise
    return {"id": str(created.id), "email": created.email, "role": created.role}


@router.get("/api/crm/dashboard")
async def dashboard(
    request: Request,
    user: CrmUser = Depends(require_crm_user),
) -> dict:
    owner_id = None if user.role == "admin" else user.id
    return await _store(request).crm_dashboard(owner_id=owner_id)

# apps/api/services/brand_kits/get_master_brand_kit.py

"""Read the master kit for a super admin, including while it's a draft."""

from core.database import maintenance_async_db_session
from services.brand_kits.schemas import BrandKitRead
from services.brand_kits.utils import brand_kit_reads, get_master_brand_kit


async def get_master_brand_kit_for_admin() -> BrandKitRead | None:
    async with maintenance_async_db_session() as maintenance_db:
        kit = await get_master_brand_kit(maintenance_db)
        reads = await brand_kit_reads(maintenance_db, [kit] if kit else [], can_edit=True)
    return reads[0] if reads else None

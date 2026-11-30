from datetime import datetime
from typing import Optional, Dict, Any, List
from fastapi import APIRouter, Depends, Request, Query, BackgroundTasks
import json
from pathlib import Path
from pydantic import BaseModel, Field

from app.api.responseVO import CommonResponse
from sqlalchemy import text, distinct, select, bindparam
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_async_db, AsyncSessionLocal
from app.auth.dependencies import require_authenticated_user
import uuid
import logging
from app.downloader.models import BtDownloaders
from app.torrents.models import TorrentInfo as torrentInfoModel
from app.torrents.models import TrackerInfo as trackerInfoModel
from app.services.downloader_api_runtime import DownloadLane, call_downloader_api
from app.core.tracker_mapper import (
    extract_tracker_host,
    is_valid_tracker_url,
    resolve_transmission_tracker_status_code,
)

# 审计日志相关导入
from app.services.audit_service import get_audit_service, extract_audit_info_from_request
from app.torrents.audit_enums import AuditOperationType, AuditOperationResult

logger = logging.getLogger(__name__)
router = APIRouter()

# 审计日志配置常量
MAX_AUDIT_LOG_ENTRIES = 10  # 批量操作时最多详细记录的条目数

# 下载器远程调用超时（秒）：保持与原客户端构造参数一致（qb 30s / tr 100s），
# 经 DownloaderApiRuntime INTERACTIVE lane 执行，复用 per-downloader 限流与超时语义
# （sync-database-blocking-remediation W2-3：async 请求端禁止裸同步下载器调用）。
_QB_CALL_TIMEOUT = 30.0
_TR_CALL_TIMEOUT = 100.0


class _DownloaderUnavailableError(Exception):
    """下载器不可用（缓存未初始化 / 不在缓存 / 已失效 / 无客户端连接）。

    对应 create_torrent 的 app.state.store 样板语义（404/503/500），
    在端点循环内以既有"单条失败计数 + 失败审计日志"方式上报，不改变 HTTP 契约。

    reason_code 为双语 P4 错误契约的稳定原因标识（msg 保持原文，前端按
    data.reasonCode 本地化，禁止按中文 msg 匹配）。
    """

    def __init__(self, message: str, reason_code: str = "DOWNLOADER_CACHE_UNAVAILABLE"):
        super().__init__(message)
        self.reason_code = reason_code


async def _get_downloader_vo_map(req: Request) -> Dict[str, Any]:
    """从 app.state.store 获取下载器缓存快照，按 downloader_id 建立索引。

    强制规范（W2-3 / backend/docs/constraints/downloader-connection.md）：
    - 禁止在端点内构造 qbClient/trClient 新建连接；客户端只能来自 app.state.store。
    - 禁止 login/logout；连接生命周期由缓存管理层管理。
    """
    app = req.app
    if not hasattr(app.state, "store"):
        raise _DownloaderUnavailableError("下载器缓存未初始化", "DOWNLOADER_CACHE_UNAVAILABLE")
    cached_downloaders = await app.state.store.get_snapshot()
    return {d.downloader_id: d for d in cached_downloaders if getattr(d, "downloader_id", None)}


def _require_downloader_vo(downloader_vo_map: Dict[str, Any], downloader_id: str) -> Any:
    """校验缓存下载器可用性并返回 VO（含 .client）。

    校验顺序与 create_torrent 样板一致：不在缓存（404 语义）→ fail_time 失效（503 语义）
    → 客户端缺失（500 语义）；失败时抛出 _DownloaderUnavailableError。
    """
    downloader_vo = downloader_vo_map.get(downloader_id)
    if not downloader_vo:
        raise _DownloaderUnavailableError(f"下载器不在缓存中 [downloader_id={downloader_id}]", "DOWNLOADER_NOT_FOUND")
    if getattr(downloader_vo, "fail_time", 0) > 0:
        raise _DownloaderUnavailableError(
            f"下载器已失效 [downloader_id={downloader_id}, nickname={getattr(downloader_vo, 'nickname', '')}]",
            "DOWNLOADER_OFFLINE",
        )
    if not getattr(downloader_vo, "client", None):
        raise _DownloaderUnavailableError(
            f"下载器客户端连接不存在 [downloader_id={downloader_id}]", "DOWNLOADER_CONNECTION_MISSING"
        )
    return downloader_vo


@router.post("/addTracker", summary="添加种子tracker地址", response_model=CommonResponse)
async def add_tracker(
    req: Request,
    background_tasks: BackgroundTasks,
    _user=Depends(require_authenticated_user),
    torrent_info_ids: str = Query(
        default="default",
        alias="torrentInfoIds",
        description="torrent_info_id列表",
        examples=["91a92a76-9640-4c50-bb03-381a4d37158c"],
    ),
    trackers: str = Query(
        default="default",
        alias="trackers",
        description="多个tracker以;分隔",
        examples=["https://ptskit.kqbhek.com1/announce.php?passkey=6fa2d880b3666a460f7ed063f7b9818b"],
    ),
    db: AsyncSession = Depends(get_async_db),
):
    """
    添加tracker

    Args:
        req: 请求头
        db: 数据库会话
        torrent_info_ids: 种子数据列表
        trackers: tracker地址

    """
    torrent_info_id_list = torrent_info_ids.split(",")
    tracker_list = trackers.split(";")
    success_count = 0
    failed_count = 0

    # 获取下载器缓存快照（禁止自建客户端连接；一次获取，循环内复用）
    try:
        downloader_vo_map = await _get_downloader_vo_map(req)
    except _DownloaderUnavailableError as e:
        logging.error(f"添加tracker失败: {str(e)}")
        return CommonResponse(status="error", msg=str(e), code="500", data={"reasonCode": e.reason_code})

    for torrent_info_id in torrent_info_id_list:
        try:
            ti_result = await db.execute(select(torrentInfoModel).where(torrentInfoModel.info_id == torrent_info_id))
            torrent = ti_result.scalar_one_or_none()
            # P1-1 修复: 删除重复的种子存在性检查
            if not torrent:
                logging.error(f"种子不存在: torrent_info_id={torrent_info_id}")
                failed_count += 1
                continue
            # 修复异步查询: 查询下载器
            dl_result = await db.execute(
                select(BtDownloaders).where(BtDownloaders.dr == 0, BtDownloaders.downloader_id == torrent.downloader_id)
            )
            downloaders = dl_result.scalars().all()

            if not downloaders:
                logging.error(f"下载器不存在: downloader_id={torrent.downloader_id}")
                failed_count += 1
                continue

            if not downloaders:
                logging.error(f"下载器不存在: downloader_id={torrent.downloader_id}")
                failed_count += 1
                continue

            # 使用变量避免重复访问downloaders[0]
            downloader = downloaders[0]
            # 从缓存获取客户端连接（替代原 qbClient/trClient 自建，强制规范）
            downloader_vo = _require_downloader_vo(downloader_vo_map, torrent.downloader_id)
            if downloader.is_qbittorrent:
                await qb_add_torrents_tracker(db, downloader_vo, tracker_list, torrent.torrent_id, torrent_info_id)
            if downloader.is_transmission:
                await tr_add_torrents_tracker(
                    db, downloader_vo, tracker_list, int(torrent.torrent_id or 0), torrent_info_id
                )

            success_count += 1

            # ========== 记录审计日志（后台任务） ==========
            # P2修复: 添加防御性检查
            audit_info = extract_audit_info_from_request(req) or {}
            background_tasks.add_task(
                _write_tracker_audit_log_async,
                operation_type=AuditOperationType.ADD_TRACKER,
                operator="admin",
                torrent_info_id=torrent_info_id,
                operation_detail={
                    "torrent_name": torrent.name,
                    "trackers": tracker_list,
                    "tracker_count": len(tracker_list),
                },
                new_value={"trackers_added": tracker_list},
                operation_result=AuditOperationResult.SUCCESS,
                downloader_id=torrent.downloader_id,
                audit_info=audit_info,
            )
            # ========== 审计日志记录结束 ==========

        except Exception as e:
            failed_count += 1
            logging.error(f"添加tracker失败: {str(e)}")

            # ========== 记录失败的审计日志（后台任务） ==========
            # P2修复: 添加防御性检查
            audit_info = extract_audit_info_from_request(req) or {}
            background_tasks.add_task(
                _write_tracker_audit_log_async,
                operation_type=AuditOperationType.ADD_TRACKER,
                operator="admin",
                torrent_info_id=torrent_info_id,
                operation_detail={"trackers": tracker_list, "tracker_count": len(tracker_list)},
                error_message=str(e),
                operation_result=AuditOperationResult.FAILED,
                downloader_id=None,
                audit_info=audit_info,
            )
            # ========== 审计日志记录结束 ==========

    return CommonResponse(
        status="success",
        msg=f"添加Tracker成功，成功: {success_count}，失败: {failed_count}",
        code="200",
        data={"success_count": success_count, "failed_count": failed_count},
    )


@router.post("/replaceTracker", summary="替换种子tracker地址", response_model=CommonResponse)
async def replace_tracker(
    req: Request,
    background_tasks: BackgroundTasks,
    _user=Depends(require_authenticated_user),
    replace_tracker_url: str = Query(
        default="default",
        alias="torrentInfoIds",
        description="被替换的tracker地址",
        examples=["https://tracker.pterclub.com/announce?passkey=e0bde7f14f78cea7d704eb157815bbdc"],
    ),
    target_tracker_url: str = Query(
        default="default",
        alias="trackers",
        description="替换成的tracker地址",
        examples=["https://tracker.pterclub.net/announce?passkey=e0bde7f14f78cea7d704eb157815bbdc"],
    ),
    db: AsyncSession = Depends(get_async_db),
):
    """
    根据tracker链接地址替换tracker

    Args:
        req: 请求头
        db: 数据库会话
        replace_tracker_url: 要被替换的tracker
        target_tracker_url: 要替换的tracker

    """
    # ========== 记录替换前的信息用于审计日志 ==========
    # 根据被替换的tracker查询相应tracker数据
    # 修复异步查询: 使用select()替代db.query()
    result = await db.execute(
        select(trackerInfoModel).where(trackerInfoModel.tracker_url == replace_tracker_url, trackerInfoModel.dr == 0)
    )
    tracker_info_list = result.scalars().all()

    if not tracker_info_list:
        return CommonResponse(
            status="error", msg="未找到要替换的tracker", code="404", data={"reasonCode": "TRACKER_NOT_FOUND"}
        )

    affected_torrents = []
    for tracker_info in tracker_info_list:
        # 修复异步查询: 查询种子信息
        ti_result = await db.execute(
            select(torrentInfoModel).where(torrentInfoModel.info_id == tracker_info.torrent_info_id)
        )
        torrent = ti_result.scalar_one_or_none()
        if torrent:
            affected_torrents.append(
                {
                    "torrent_info_id": torrent.info_id,
                    "torrent_name": torrent.name,
                    "downloader_id": torrent.downloader_id,
                }
            )
    # ========== 审计日志信息获取结束 ==========

    # 作废所有旧数据
    await db.execute(
        text("update tracker_info set update_time=CURRENT_TIMESTAMP,dr=1 where tracker_url = :tracker_url and dr = 0"),
        {"tracker_url": replace_tracker_url},
    )
    torrent_info_id_list = []
    for row in tracker_info_list:
        torrent_info_id_list.append(row.torrent_info_id)
        # 根据旧数据生成新数据
        row.tracker_id = str(uuid.uuid4())
        row.tracker_url = target_tracker_url
        db.add(row)
    # 查询相应的下载器id
    # 查询相应的下载器id
    # 修复异步查询: 使用select(distinct())替代db.query(distinct())
    dl_id_result = await db.execute(
        select(distinct(torrentInfoModel.downloader_id)).where(
            torrentInfoModel.info_id.in_(torrent_info_id_list), torrentInfoModel.dr == 0
        )
    )
    downloader_id_list = dl_id_result.all()
    # 获取下载器缓存快照（禁止自建客户端连接；一次获取，循环内复用）
    try:
        downloader_vo_map = await _get_downloader_vo_map(req)
    except _DownloaderUnavailableError as e:
        logging.error(f"替换tracker失败: {str(e)}")
        return CommonResponse(status="error", msg=str(e), code="500", data={"reasonCode": e.reason_code})

    # 成功/失败计数（与 modify_tracker:321-322 对齐）
    success_count = 0
    failed_count = 0
    # 根据下载器id循环修改
    for dl_row in downloader_id_list:
        downloader_id = dl_row[0]
        torrent_id_list = []
        # 修复异步查询: 查询下载器
        dl_result = await db.execute(select(BtDownloaders).where(BtDownloaders.downloader_id == downloader_id))
        downloader = dl_result.scalar_one_or_none()

        if not downloader:
            logging.error(f"下载器不存在: downloader_id={downloader_id}")
            # 与 modify_tracker:343-344 对齐：下载器缺失计为失败
            failed_count += 1
            continue
        # 修复异步查询: 查询torrent_id列表
        result = await db.execute(
            select(torrentInfoModel.torrent_id).where(
                torrentInfoModel.info_id.in_(torrent_info_id_list),
                torrentInfoModel.dr == 0,
                torrentInfoModel.downloader_id == downloader_id,
            )
        )
        torrent_ids = result.all()

        for torrent_id in torrent_ids:
            if downloader.is_qbittorrent:
                torrent_id_list.append(torrent_id[0])
            if downloader.is_transmission:
                torrent_id_list.append(int(torrent_id[0]))
        # RPC 调用兜底（修复 prod-hotfix-2026-07-19 同类风险）：
        # qb_replace_tracker/tr_replace_tracker 内部无 try/except，transmission_rpc
        # 序列化阶段抛 TypeError 或 qbittorrentapi 内部抛 ValueError 时会直接冒泡到
        # 全局 500。与 add_tracker:119 / modify_tracker:325 模式对齐，单个下载器失败
        # 不影响其它下载器处理，返回部分成功结果。
        # 注：try 只覆盖 RPC 调用，不覆盖 db 查询（保持原有查询语义）。
        try:
            # 从缓存获取客户端连接（替代原 qbClient/trClient 自建，强制规范）
            downloader_vo = _require_downloader_vo(downloader_vo_map, downloader_id)
            if downloader.is_qbittorrent:
                await qb_replace_tracker(downloader_vo, replace_tracker_url, target_tracker_url, torrent_id_list)
            if downloader.is_transmission:
                await tr_replace_tracker(downloader_vo, replace_tracker_url, target_tracker_url, torrent_id_list)
            success_count += 1
        except Exception as e:
            failed_count += 1
            logging.error(f"替换下载器 {downloader_id} 的 tracker 失败: {str(e)}")

            # ========== 记录失败的审计日志（后台任务，对齐 modify_tracker:390-407）==========
            audit_info = extract_audit_info_from_request(req) or {}
            background_tasks.add_task(
                _write_tracker_audit_log_async,
                operation_type=AuditOperationType.UPDATE_TRACKER,
                operator="admin",
                torrent_info_id=None,  # 下载器维度失败，无具体种子
                operation_detail={
                    "operation": "replace",
                    "downloader_id": downloader_id,
                    "old_tracker_url": replace_tracker_url,
                    "new_tracker_url": target_tracker_url,
                    "torrent_count": len(torrent_id_list),
                },
                error_message=str(e),
                operation_result=AuditOperationResult.FAILED,
                downloader_id=downloader_id,
                audit_info=audit_info,
            )
            # ========== 审计日志记录结束 ==========
    await db.commit()

    # ========== 记录审计日志（后台任务） ==========
    # P0修复: 确保数据完整性检查
    if affected_torrents:
        audit_info = extract_audit_info_from_request(req) or {}

        # 创建数据副本，避免引用问题
        affected_torrents_copy = [
            {
                "torrent_info_id": t["torrent_info_id"],
                "torrent_name": t["torrent_name"],
                "downloader_id": t["downloader_id"],
            }
            for t in affected_torrents
        ]

        # 使用BackgroundTasks在后台执行审计日志写入
        background_tasks.add_task(
            _write_replace_tracker_audit_log_batch,
            affected_torrents=affected_torrents_copy,
            replace_tracker_url=replace_tracker_url,
            target_tracker_url=target_tracker_url,
            audit_info=audit_info,
        )
    # ========== 审计日志记录结束 ==========

    return CommonResponse(
        status="success",
        msg=f"替换Tracker完成，成功: {success_count}，失败: {failed_count}",
        code="200",
        data={
            "affected_count": len(affected_torrents),  # 向后兼容
            "success_count": success_count,
            "failed_count": failed_count,
        },
    )


@router.post("/modifyTracker", summary="更改种子tracker地址", response_model=CommonResponse)
async def modify_tracker(
    req: Request,
    background_tasks: BackgroundTasks,
    _user=Depends(require_authenticated_user),
    torrent_info_ids: str = Query(
        default="default",
        alias="torrentInfoIds",
        description="torrent_info_id列表",
        examples=["91a92a76-9640-4c50-bb03-381a4d37158c"],
    ),
    trackers: str = Query(
        default="default",
        alias="trackers",
        description="多个tracker以;分隔",
        examples=["https://ptskit.kqbhek.com1/announce.php?passkey=6fa2d880b3666a460f7ed063f7b9818b"],
    ),
    db: AsyncSession = Depends(get_async_db),
):
    """
    修改tracker

    Args:
        req: 请求头
        db: 数据库会话
        torrent_info_ids: 种子数据列表
        trackers: tracker地址

    """
    torrent_info_id_list = torrent_info_ids.split(",")
    tracker_list = trackers.split(";")
    success_count = 0
    failed_count = 0

    # 获取下载器缓存快照（禁止自建客户端连接；一次获取，循环内复用）
    try:
        downloader_vo_map = await _get_downloader_vo_map(req)
    except _DownloaderUnavailableError as e:
        logging.error(f"修改tracker失败: {str(e)}")
        return CommonResponse(status="error", msg=str(e), code="500", data={"reasonCode": e.reason_code})

    for torrent_info_id in torrent_info_id_list:
        try:
            # 获取修改前的tracker信息
            # 修复异步查询: 使用select()替代db.query()
            result = await db.execute(
                select(trackerInfoModel).where(
                    trackerInfoModel.torrent_info_id == torrent_info_id, trackerInfoModel.dr == 0
                )
            )
            old_trackers = result.scalars().all()

            old_tracker_urls = [t.tracker_url for t in old_trackers]

            # 修复异步查询: 查询种子信息
            ti_result = await db.execute(select(torrentInfoModel).where(torrentInfoModel.info_id == torrent_info_id))
            torrent = ti_result.scalar_one_or_none()

            if not torrent:
                logging.error(f"种子不存在: torrent_info_id={torrent_info_id}")
                failed_count += 1
                continue
            # 修复异步查询: 查询下载器
            dl_result = await db.execute(
                select(BtDownloaders).where(BtDownloaders.dr == 0, BtDownloaders.downloader_id == torrent.downloader_id)
            )
            downloaders = dl_result.scalars().all()

            if not downloaders:
                logging.error(f"下载器不存在: downloader_id={torrent.downloader_id}")
                failed_count += 1
                continue

            # 从缓存获取客户端连接（替代原 qbClient/trClient 自建，强制规范）
            downloader_vo = _require_downloader_vo(downloader_vo_map, torrent.downloader_id)
            if downloaders[0].is_qbittorrent:
                await qb_change_torrents_tracker(db, downloader_vo, tracker_list, torrent.torrent_id)
            if downloaders[0].is_transmission:
                await tr_change_torrents_tracker(db, downloader_vo, tracker_list, int(torrent.torrent_id or 0))

            success_count += 1

            # ========== 记录审计日志（后台任务） ==========
            # P2修复: 添加防御性检查
            audit_info = extract_audit_info_from_request(req) or {}
            background_tasks.add_task(
                _write_tracker_audit_log_async,
                operation_type=AuditOperationType.UPDATE_TRACKER,
                operator="admin",
                torrent_info_id=torrent_info_id,
                operation_detail={
                    "torrent_name": torrent.name,
                    "operation": "modify",
                    "old_trackers": old_tracker_urls,
                    "new_trackers": tracker_list,
                    "tracker_count": len(tracker_list),
                },
                old_value={"trackers": old_tracker_urls},
                new_value={"trackers": tracker_list},
                operation_result=AuditOperationResult.SUCCESS,
                downloader_id=torrent.downloader_id,
                audit_info=audit_info,
            )
            # ========== 审计日志记录结束 ==========

        except Exception as e:
            failed_count += 1
            logging.error(f"修改tracker失败: {str(e)}")

            # ========== 记录失败的审计日志（后台任务） ==========
            # P2修复: 添加防御性检查
            audit_info = extract_audit_info_from_request(req) or {}
            background_tasks.add_task(
                _write_tracker_audit_log_async,
                operation_type=AuditOperationType.UPDATE_TRACKER,
                operator="admin",
                torrent_info_id=torrent_info_id,
                operation_detail={
                    "operation": "modify",
                    "new_trackers": tracker_list,
                    "tracker_count": len(tracker_list),
                },
                error_message=str(e),
                operation_result=AuditOperationResult.FAILED,
                downloader_id=None,
                audit_info=audit_info,
            )
            # ========== 审计日志记录结束 ==========

    return CommonResponse(
        status="success",
        msg=f"修改Tracker成功，成功: {success_count}，失败: {failed_count}",
        code="200",
        data={"success_count": success_count, "failed_count": failed_count},
    )


class TrackerByDownloaderRequest(BaseModel):
    """Tracker批量操作请求（按下载器触发，服务端解析种子范围）"""

    downloader_id: str = Field(..., description="下载器ID")
    trackers: str = Field(..., description="tracker地址列表，多个以;分隔")


async def _apply_tracker_op_by_downloader(
    req: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession,
    downloader_id: str,
    tracker_list: List[str],
    operation: str,
) -> CommonResponse:
    """对指定下载器下全部种子批量添加/替换 tracker 的共享执行体。

    与 addTracker/modifyTracker 的差异仅在种子范围解析：按 downloader_id 服务端
    查全量（torrentInfoModel.dr=0），前端不传种子列表——移动端无多选的触发形态，
    同时免除 torrentInfoIds 走 Query 参数的 URL 长度上限。执行体复用既有
    per-torrent qb/tr helper；客户端连接强制走 app.state.store 缓存
    （backend/docs/constraints/downloader-connection.md）。
    审计采用单条汇总（同 reannounce-by-downloader），避免千级种子逐条刷审计日志。
    """
    if not tracker_list:
        return CommonResponse(
            status="error", msg="tracker地址列表不能为空", code="400", data={"reasonCode": "TRACKER_URL_REQUIRED"}
        )

    # 下载器行存在性校验（类型判定依据；不存在即整体失败）
    dl_result = await db.execute(
        select(BtDownloaders).where(BtDownloaders.dr == 0, BtDownloaders.downloader_id == downloader_id)
    )
    downloader_row = dl_result.scalars().first()
    if not downloader_row:
        return CommonResponse(
            status="error",
            msg=f"下载器不存在: downloader_id={downloader_id}",
            code="404",
            data={"reasonCode": "DOWNLOADER_NOT_FOUND"},
        )

    # 获取下载器缓存快照（禁止自建客户端连接；一次获取，循环内复用）
    try:
        downloader_vo_map = await _get_downloader_vo_map(req)
        downloader_vo = _require_downloader_vo(downloader_vo_map, downloader_id)
    except _DownloaderUnavailableError as e:
        logging.error(f"按下载器{'添加' if operation == 'add' else '修改'}tracker失败: {str(e)}")
        return CommonResponse(status="error", msg=str(e), code="500", data={"reasonCode": e.reason_code})

    ti_result = await db.execute(
        select(torrentInfoModel).where(torrentInfoModel.downloader_id == downloader_id, torrentInfoModel.dr == 0)
    )
    torrents = ti_result.scalars().all()
    if not torrents:
        return CommonResponse(
            status="error", msg="该下载器下没有种子", code="404", data={"reasonCode": "DOWNLOADER_NO_TORRENTS"}
        )

    success_count = 0
    failed_count = 0
    for torrent in torrents:
        try:
            if operation == "add":
                if downloader_row.is_qbittorrent:
                    await qb_add_torrents_tracker(db, downloader_vo, tracker_list, torrent.torrent_id, torrent.info_id)
                if downloader_row.is_transmission:
                    await tr_add_torrents_tracker(
                        db, downloader_vo, tracker_list, int(torrent.torrent_id or 0), torrent.info_id
                    )
            else:
                if downloader_row.is_qbittorrent:
                    await qb_change_torrents_tracker(db, downloader_vo, tracker_list, torrent.torrent_id)
                if downloader_row.is_transmission:
                    await tr_change_torrents_tracker(db, downloader_vo, tracker_list, int(torrent.torrent_id or 0))
            success_count += 1
        except Exception as e:  # noqa: BLE001 单条失败不断整体循环（与 addTracker 口径一致）
            failed_count += 1
            logging.error(
                f"按下载器{'添加' if operation == 'add' else '修改'}tracker单条失败 "
                f"[downloader_id={downloader_id}, info_id={torrent.info_id}]: {str(e)}"
            )

    # 汇总审计（后台任务）：一条记录携带范围与计数，替代 per-torrent 刷库
    audit_info = extract_audit_info_from_request(req) or {}
    background_tasks.add_task(
        _write_tracker_audit_log_async,
        operation_type=AuditOperationType.ADD_TRACKER if operation == "add" else AuditOperationType.UPDATE_TRACKER,
        operator="admin",
        torrent_info_id=None,
        operation_detail={
            "operation": f"{operation}_by_downloader",
            "downloader_id": downloader_id,
            "torrent_count": len(torrents),
            "success_count": success_count,
            "failed_count": failed_count,
            "trackers": tracker_list,
            "tracker_count": len(tracker_list),
        },
        new_value={"trackers": tracker_list},
        operation_result=(
            AuditOperationResult.SUCCESS
            if failed_count == 0
            else AuditOperationResult.PARTIAL if success_count > 0 else AuditOperationResult.FAILED
        ),
        downloader_id=downloader_id,
        audit_info=audit_info,
    )

    op_label = "添加" if operation == "add" else "修改"
    return CommonResponse(
        status="success",
        msg=f"按下载器{op_label}Tracker完成，成功: {success_count}，失败: {failed_count}",
        code="200",
        data={"success_count": success_count, "failed_count": failed_count},
    )


@router.post("/addTracker-by-downloader", summary="按下载器添加种子tracker地址", response_model=CommonResponse)
async def add_tracker_by_downloader(
    req_data: TrackerByDownloaderRequest,
    req: Request,
    background_tasks: BackgroundTasks,
    _user=Depends(require_authenticated_user),
    db: AsyncSession = Depends(get_async_db),
):
    """对该下载器下全部种子添加 tracker（服务端解析种子范围，无 URL 长度上限）"""
    tracker_list = [t.strip() for t in req_data.trackers.split(";") if t.strip()]
    return await _apply_tracker_op_by_downloader(req, background_tasks, db, req_data.downloader_id, tracker_list, "add")


@router.post("/modifyTracker-by-downloader", summary="按下载器更改种子tracker地址", response_model=CommonResponse)
async def modify_tracker_by_downloader(
    req_data: TrackerByDownloaderRequest,
    req: Request,
    background_tasks: BackgroundTasks,
    _user=Depends(require_authenticated_user),
    db: AsyncSession = Depends(get_async_db),
):
    """对该下载器下全部种子替换 tracker 列表（完全替换语义同 modifyTracker，服务端解析种子范围）"""
    tracker_list = [t.strip() for t in req_data.trackers.split(";") if t.strip()]
    return await _apply_tracker_op_by_downloader(
        req, background_tasks, db, req_data.downloader_id, tracker_list, "modify"
    )


async def qb_add_torrents_tracker(db, downloader_vo, todo_tracker_list, torrent_id, torrent_info_id):
    """根据qBittorrent的种子数据添加tracker（经 INTERACTIVE lane 调用，禁止裸同步调用）

    P0-04 修复：sync def 改为 async def（调用点 add_tracker 已 await）；
    客户端来自 app.state.store（downloader_vo.client），不再自建 qbClient；
    全部下载器调用走 call_downloader_api，db.commit() 正确 await。
    """
    downloader_id = downloader_vo.downloader_id
    client = downloader_vo.client
    # 30秒超时（与原 REQUESTS_ARGS timeout 一致）
    torrents = await call_downloader_api(
        downloader_id,
        DownloadLane.INTERACTIVE,
        client.torrents_info,
        kwargs={"torrent_hashes": torrent_id},
        timeout=_QB_CALL_TIMEOUT,
        operation="qb_add_torrents_tracker_info",
    )
    torrent = torrents[0]
    await call_downloader_api(
        downloader_id,
        DownloadLane.INTERACTIVE,
        torrent.add_trackers,
        args=(todo_tracker_list,),
        timeout=_QB_CALL_TIMEOUT,
        operation="qb_add_torrents_tracker_add",
    )
    current_time = datetime.now()
    for tracker in torrent.trackers:
        tracker_url = str(tracker["url"] or "")
        # 防御：拦截历史污染条目（非法 scheme 的 tracker URL）入库
        if not is_valid_tracker_url(tracker_url):
            continue
        if todo_tracker_list.__contains__(tracker_url):
            tracker_info = trackerInfoModel(
                tracker_id=str(uuid.uuid4()),
                torrent_info_id=torrent_info_id,
                tracker_name=tracker["url"],
                tracker_url=tracker["url"],
                tracker_host=extract_tracker_host(tracker_url),
                last_announce_succeeded=tracker["status"],
                last_announce_msg=tracker["msg"],
                last_scrape_succeeded=tracker["status"],
                last_scrape_msg=tracker["msg"],
                create_time=current_time,
                create_by="admin",
                update_time=current_time,
                update_by="admin",
                dr=0,
            )
            db.add(tracker_info)
    await db.commit()


async def tr_add_torrents_tracker(db, downloader_vo, todo_tracker_list, torrent_id, torrent_info_id):
    """
    根据transmission的种子数据结添加tracker

    Args:
        db: 数据库会话
        downloader_vo: 来自 app.state.store 的下载器缓存对象（含 .client/.downloader_id）
        todo_tracker_list: 目标trackerList
        torrent_id: 需要添加的种子id
        torrent_info_id: 种子主键
    """
    downloader_id = downloader_vo.downloader_id
    client = downloader_vo.client
    new_tracker_list = []
    # 修复异步查询: 查询现有tracker
    result = await db.execute(
        select(trackerInfoModel.tracker_url).where(
            trackerInfoModel.torrent_info_id == torrent_info_id, trackerInfoModel.dr == 0
        )
    )
    exit_tracker_list = result.all()
    new_count = todo_tracker_list.__len__()
    for row in exit_tracker_list:
        # 拦截 DB 中历史污染 URL（非法 scheme）回流 Transmission
        if not is_valid_tracker_url(str(row[0] or "")):
            continue
        if todo_tracker_list.count(row[0]) == 0:
            todo_tracker_list.append(row[0])
        else:
            new_count -= 1
    if new_count == 0:
        return
    sub_tracker_list = []
    for row in todo_tracker_list:
        sub_tracker_list.extend(row.split(";"))
    new_tracker_list.append(sub_tracker_list)

    # 该语句效果是直接已list替换tracker
    await call_downloader_api(
        downloader_id,
        DownloadLane.INTERACTIVE,
        client.change_torrent,
        args=(torrent_id,),
        kwargs={"tracker_list": new_tracker_list},
        timeout=_TR_CALL_TIMEOUT,
        operation="tr_add_torrents_tracker_change",
    )
    # 同步修改tracker记录状态
    torrent_info = await call_downloader_api(
        downloader_id,
        DownloadLane.INTERACTIVE,
        client.get_torrent,
        args=(torrent_id,),
        timeout=_TR_CALL_TIMEOUT,
        operation="tr_add_torrents_tracker_get",
    )
    # 添加新tracker数据
    current_time = datetime.now()
    for tracker_status in torrent_info.tracker_stats:
        if exit_tracker_list.count(tracker_status.fields.get("announce")) == 0:
            # 修复异步查询: 先查询torrent_info_id
            result = await db.execute(
                select(torrentInfoModel.info_id).where(
                    torrentInfoModel.torrent_id == str(torrent_info.id),
                    torrentInfoModel.downloader_id == downloader_id,
                )
            )
            info_id_result = result.first()

            if not info_id_result:
                continue

            tr_announce_url = str(tracker_status.fields.get("announce") or "")
            tracker_info = trackerInfoModel(
                tracker_id=str(uuid.uuid4()),
                torrent_info_id=info_id_result[0],
                tracker_name=tracker_status.site_name,
                tracker_url=tracker_status.fields.get("announce"),
                tracker_host=extract_tracker_host(tr_announce_url),
                last_announce_succeeded=resolve_transmission_tracker_status_code(tracker_status, "announce"),
                last_announce_msg=tracker_status.last_announce_result,
                last_scrape_succeeded=resolve_transmission_tracker_status_code(tracker_status, "scrape"),
                last_scrape_msg=tracker_status.last_scrape_result,
                create_time=current_time,
                create_by="admin",
                update_time=current_time,
                update_by="admin",
                dr=0,
            )
            db.add(tracker_info)
    await db.commit()


async def qb_change_torrents_tracker(db, downloader_vo, todo_tracker_list, torrent_id):
    """
    根据qbittorrent的种子数据结修改tracker

    Args:
        db: 数据库会话
        downloader_vo: 来自 app.state.store 的下载器缓存对象（含 .client/.downloader_id）
        todo_tracker_list: 目标trackerList
        torrent_id: 需要修改的种子id
    """
    downloader_id = downloader_vo.downloader_id
    client = downloader_vo.client
    # 30秒超时（与原 REQUESTS_ARGS timeout 一致）
    torrents = await call_downloader_api(
        downloader_id,
        DownloadLane.INTERACTIVE,
        client.torrents_info,
        kwargs={"torrent_hashes": torrent_id},
        timeout=_QB_CALL_TIMEOUT,
        operation="qb_change_torrents_tracker_info",
    )
    torrent = torrents[0]
    # 移除旧的tracker
    for tracker in torrent.trackers:
        url = str(tracker["url"])
        if url.__contains__("DHT") or url.__contains__("PeX") or url.__contains__("LSD"):
            continue
        await call_downloader_api(
            downloader_id,
            DownloadLane.INTERACTIVE,
            torrent.remove_trackers,
            args=(url,),
            timeout=_QB_CALL_TIMEOUT,
            operation="qb_change_torrents_tracker_remove",
        )

    # 逻辑删除旧tracker数据
    await db.execute(
        text(
            "update tracker_info set update_time=CURRENT_TIMESTAMP,dr=1 where torrent_info_id in (select info_id from torrent_info where torrent_id=:torrent_id and downloader_id=:downloader_id);"
        ),
        {"torrent_id": torrent.hash, "downloader_id": downloader_id},
    )
    # 添加新tracker
    await call_downloader_api(
        downloader_id,
        DownloadLane.INTERACTIVE,
        torrent.add_trackers,
        args=(todo_tracker_list,),
        timeout=_QB_CALL_TIMEOUT,
        operation="qb_change_torrents_tracker_add",
    )
    current_time = datetime.now()

    # 添加新tracker前先查询torrent_info_id(只需查询一次)
    result = await db.execute(
        select(torrentInfoModel.info_id).where(
            torrentInfoModel.torrent_id == torrent.hash, torrentInfoModel.downloader_id == downloader_id
        )
    )
    info_id_result = result.first()

    if not info_id_result:
        logging.error(f"找不到种子信息: torrent_id={torrent.hash}")
        return

    torrent_info_id_value = info_id_result[0]

    for tracker in torrent.trackers:
        url = str(tracker["url"])
        if url.__contains__("DHT") or url.__contains__("PeX") or url.__contains__("LSD"):
            continue
        if not is_valid_tracker_url(url):
            # 防御：拦截历史污染条目（非法 scheme）入库
            continue

        tracker_info = trackerInfoModel(
            tracker_id=str(uuid.uuid4()),
            torrent_info_id=torrent_info_id_value,
            tracker_name=tracker["url"],
            tracker_url=tracker["url"],
            tracker_host=extract_tracker_host(url),
            last_announce_succeeded=tracker["status"],
            last_announce_msg=tracker["msg"],
            last_scrape_succeeded=tracker["status"],
            last_scrape_msg=tracker["msg"],
            create_time=current_time,
            create_by="admin",
            update_time=current_time,
            update_by="admin",
            dr=0,
        )
        db.add(tracker_info)
    await db.commit()

    return


async def tr_change_torrents_tracker(db, downloader_vo, todo_tracker_list, torrent_id):
    """
    根据transmission的种子数据结修改tracker

    Args:
        db: 数据库会话
        downloader_vo: 来自 app.state.store 的下载器缓存对象（含 .client/.downloader_id）
        todo_tracker_list: 目标trackerList
        torrent_id: 需要修改的种子id
    """
    downloader_id = downloader_vo.downloader_id
    client = downloader_vo.client
    new_tracker_list = []
    for row in todo_tracker_list:
        sub_tracker_list = row.split(";")
        new_tracker_list.append(sub_tracker_list)

    # 该语句效果是直接已list替换tracker
    await call_downloader_api(
        downloader_id,
        DownloadLane.INTERACTIVE,
        client.change_torrent,
        args=(torrent_id,),
        kwargs={"tracker_list": new_tracker_list},
        timeout=_TR_CALL_TIMEOUT,
        operation="tr_change_torrents_tracker_change",
    )
    # 同步修改tracker记录状态
    torrent_info = await call_downloader_api(
        downloader_id,
        DownloadLane.INTERACTIVE,
        client.get_torrent,
        args=(torrent_id,),
        timeout=_TR_CALL_TIMEOUT,
        operation="tr_change_torrents_tracker_get",
    )
    # 逻辑删除旧tracker数据
    await db.execute(
        text(
            "update tracker_info set update_time=CURRENT_TIMESTAMP,dr=1 where torrent_info_id in (select info_id from torrent_info where torrent_id=:torrent_id and downloader_id=:downloader_id);"
        ),
        {"torrent_id": str(torrent_info.id), "downloader_id": downloader_id},
    )
    # 添加新tracker数据
    current_time = datetime.now()

    # 先查询torrent_info_id(只需查询一次)
    result = await db.execute(
        select(torrentInfoModel.info_id).where(
            torrentInfoModel.torrent_id == str(torrent_info.id),
            torrentInfoModel.downloader_id == downloader_id,
        )
    )
    info_id_result = result.first()

    if not info_id_result:
        logging.error(f"找不到种子信息: torrent_id={torrent_info.id}")
        return

    torrent_info_id_value = info_id_result[0]

    for tracker_status in torrent_info.tracker_stats:
        tr_announce_url = str(tracker_status.fields.get("announce") or "")
        tracker_info = trackerInfoModel(
            tracker_id=str(uuid.uuid4()),
            torrent_info_id=torrent_info_id_value,
            tracker_name=tracker_status.site_name,
            tracker_url=tracker_status.fields.get("announce"),
            tracker_host=extract_tracker_host(tr_announce_url),
            last_announce_succeeded=resolve_transmission_tracker_status_code(tracker_status, "announce"),
            last_announce_msg=tracker_status.last_announce_result,
            last_scrape_succeeded=resolve_transmission_tracker_status_code(tracker_status, "scrape"),
            last_scrape_msg=tracker_status.last_scrape_result,
            create_time=current_time,
            create_by="admin",
            update_time=current_time,
            update_by="admin",
            dr=0,
        )
        db.add(tracker_info)
    await db.commit()


async def qb_replace_tracker(downloader_vo, replace_tracker_url, target_tracker_url, torrent_id_list):
    """替换 qBittorrent 种子 tracker（经 INTERACTIVE lane 调用，禁止裸同步调用）

    P0-04 修复：sync def 改为 async def（调用点 replace_tracker 已 await）；
    客户端来自 app.state.store（downloader_vo.client），不再自建 qbClient。
    """
    downloader_id = downloader_vo.downloader_id
    client = downloader_vo.client
    for torrent_id in torrent_id_list:
        # 30秒超时（与原 REQUESTS_ARGS timeout 一致）
        torrents = await call_downloader_api(
            downloader_id,
            DownloadLane.INTERACTIVE,
            client.torrents_info,
            kwargs={"torrent_hashes": torrent_id},
            timeout=_QB_CALL_TIMEOUT,
            operation="qb_replace_tracker_info",
        )
        torrent = torrents[0]
        # 移除要替换的tracker
        await call_downloader_api(
            downloader_id,
            DownloadLane.INTERACTIVE,
            torrent.remove_trackers,
            args=(replace_tracker_url,),
            timeout=_QB_CALL_TIMEOUT,
            operation="qb_replace_tracker_remove",
        )
        await call_downloader_api(
            downloader_id,
            DownloadLane.INTERACTIVE,
            torrent.add_trackers,
            args=(target_tracker_url,),
            timeout=_QB_CALL_TIMEOUT,
            operation="qb_replace_tracker_add",
        )


async def tr_replace_tracker(downloader_vo, replace_tracker_url, target_tracker_url, torrent_id_list):
    """替换 Transmission 种子 tracker（经 INTERACTIVE lane 调用，禁止裸同步调用）

    P0-04 修复：sync def 改为 async def（调用点 replace_tracker 已 await）；
    客户端来自 app.state.store（downloader_vo.client），不再自建 trClient。
    """
    downloader_id = downloader_vo.downloader_id
    client = downloader_vo.client

    for torrent_id in torrent_id_list:
        # 获取当前种子的所有tracker
        tr_torrent_info = await call_downloader_api(
            downloader_id,
            DownloadLane.INTERACTIVE,
            client.get_torrent,
            args=(torrent_id,),
            timeout=_TR_CALL_TIMEOUT,
            operation="tr_replace_tracker_get",
        )

        # 构建新的tracker列表
        # 策略：将每个tracker作为一个独立的tier，保持原有顺序
        # 如果遇到要替换的tracker，使用新URL
        new_tracker_list = []

        for tracker_status in tr_torrent_info.tracker_stats:
            tracker_url = tracker_status.fields.get("announce")

            if tracker_url == replace_tracker_url:
                # 替换为新的tracker URL（作为单独的tier）
                new_tracker_list.append([target_tracker_url])
            else:
                # 保留原有tracker（作为单独的tier）
                new_tracker_list.append([tracker_url])

        # 防御性检查
        if not new_tracker_list:
            logging.warning(f"警告: 种子 {torrent_id} 的tracker列表为空，跳过替换操作")
            continue

        # 调用Transmission API替换tracker
        await call_downloader_api(
            downloader_id,
            DownloadLane.INTERACTIVE,
            client.change_torrent,
            args=(torrent_id,),
            kwargs={"tracker_list": new_tracker_list},
            timeout=_TR_CALL_TIMEOUT,
            operation="tr_replace_tracker_change",
        )


# ========== 审计日志辅助函数 ==========


async def _write_replace_tracker_audit_log_batch(
    affected_torrents: List[Dict[str, Any]],
    replace_tracker_url: str,
    target_tracker_url: str,
    audit_info: Optional[Dict[str, Any]] = None,
):
    """批量记录替换tracker操作的审计日志"""
    try:
        async with AsyncSessionLocal() as async_db:
            audit_service = await get_audit_service(async_db)

            # 为每个受影响的种子记录审计日志（最多MAX_AUDIT_LOG_ENTRIES个）
            for torrent_info in affected_torrents[:MAX_AUDIT_LOG_ENTRIES]:
                await audit_service.log_operation(
                    operation_type=AuditOperationType.UPDATE_TRACKER,
                    operator="admin",
                    torrent_info_id=torrent_info["torrent_info_id"],
                    operation_detail={
                        "torrent_name": torrent_info["torrent_name"],
                        "operation": "replace",
                        "old_tracker_url": replace_tracker_url,
                        "new_tracker_url": target_tracker_url,
                        "affected_torrents_count": len(affected_torrents),
                    },
                    old_value={"tracker_url": replace_tracker_url},
                    new_value={"tracker_url": target_tracker_url},
                    operation_result=AuditOperationResult.SUCCESS,
                    downloader_id=torrent_info["downloader_id"],
                    **(audit_info or {}),
                )

            # 如果影响的种子超过MAX_AUDIT_LOG_ENTRIES个，记录一条汇总日志
            if len(affected_torrents) > MAX_AUDIT_LOG_ENTRIES:
                await audit_service.log_operation(
                    operation_type=AuditOperationType.BATCH_OPERATION,
                    operator="admin",
                    operation_detail={
                        "operation": "batch_replace_tracker",
                        "old_tracker_url": replace_tracker_url,
                        "new_tracker_url": target_tracker_url,
                        "total_affected_torrents": len(affected_torrents),
                        "logged_torrents": MAX_AUDIT_LOG_ENTRIES,
                        "note": f"仅详细记录前{MAX_AUDIT_LOG_ENTRIES}条，共{len(affected_torrents)}条",
                    },
                    operation_result=AuditOperationResult.SUCCESS,
                    **(audit_info or {}),
                )
    except Exception as audit_error:
        logging.error(f"记录审计日志失败: {str(audit_error)}")

        # P1修复: 添加审计日志备份机制
        try:
            # 创建备份目录
            backup_dir = Path("logs/audit_backup")
            backup_dir.mkdir(parents=True, exist_ok=True)

            # 写入备份文件
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]  # 毫秒精度
            backup_file = backup_dir / f"audit_replace_tracker_{timestamp}.json"

            backup_data = {
                "timestamp": datetime.now().isoformat(),
                "operation": "replace_tracker",
                "error": str(audit_error),
                "affected_torrents_count": len(affected_torrents),
                "replace_tracker_url": replace_tracker_url,
                "target_tracker_url": target_tracker_url,
                "audit_info": audit_info,
                "torrents_sample": affected_torrents[:5],  # 保存前5条作为样本
            }

            with open(backup_file, "w", encoding="utf-8") as f:
                json.dump(backup_data, f, ensure_ascii=False, indent=2)

            logging.info(f"审计日志已备份到: {backup_file}")
        except Exception as backup_error:
            logging.critical(f"审计日志备份失败: {str(backup_error)}")


async def _write_tracker_audit_log_async(
    operation_type: str,
    operator: str,
    torrent_info_id: Optional[str],
    operation_detail: Dict[str, Any],
    downloader_id: Optional[str],
    operation_result: str,
    error_message: Optional[str] = None,
    new_value: Optional[Dict[str, Any]] = None,
    old_value: Optional[Dict[str, Any]] = None,
    audit_info: Optional[Dict[str, Any]] = None,
):
    """异步写入tracker审计日志的辅助函数"""
    try:
        async with AsyncSessionLocal() as async_db:
            audit_service = await get_audit_service(async_db)
            await audit_service.log_operation(
                operation_type=operation_type,
                operator=operator,
                torrent_info_id=torrent_info_id,
                operation_detail=operation_detail,
                old_value=old_value,
                new_value=new_value,
                operation_result=operation_result,
                error_message=error_message,
                downloader_id=downloader_id,
                **(audit_info or {}),
            )
    except Exception as audit_error:
        logging.error(f"记录审计日志失败: {str(audit_error)}")

        # P1修复: 添加审计日志备份机制
        try:
            # 创建备份目录
            backup_dir = Path("logs/audit_backup")
            backup_dir.mkdir(parents=True, exist_ok=True)

            # 写入备份文件
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]  # 毫秒精度
            backup_file = backup_dir / f"audit_tracker_op_{timestamp}.json"

            backup_data = {
                "timestamp": datetime.now().isoformat(),
                "operation_type": operation_type,
                "operator": operator,
                "torrent_info_id": torrent_info_id,
                "operation_detail": operation_detail,
                "downloader_id": downloader_id,
                "operation_result": operation_result,
                "error_message": error_message,
                "old_value": old_value,
                "new_value": new_value,
                "audit_info": audit_info,
                "original_error": str(audit_error),
            }

            with open(backup_file, "w", encoding="utf-8") as f:
                json.dump(backup_data, f, ensure_ascii=False, indent=2)

            logging.info(f"审计日志已备份到: {backup_file}")
        except Exception as backup_error:
            logging.critical(f"审计日志备份失败: {str(backup_error)}")


# ============ 污染 tracker 清理（qB 5.0+ repr 污染适配） ============


@router.post(
    "/cleanupPollutedTrackers", summary="清理污染tracker（历史bug写入的非法URL条目）", response_model=CommonResponse
)
async def cleanup_polluted_trackers(
    req: Request,
    background_tasks: BackgroundTasks,
    _user=Depends(require_authenticated_user),
    downloader_id: str = Query(default="", description="限定下载器ID；空=全部下载器"),
    dry_run: bool = Query(default=False, description="只统计不执行清理"),
    db: AsyncSession = Depends(get_async_db),
):
    """清理 qBittorrent 端与数据库中的污染 tracker。

    背景：采集侧曾用属性赋值缓存 trackers，触发 qbittorrent-api
    TorrentDictionary.trackers 的 property setter（add_trackers 远程写），
    把 Tracker 对象 repr 整段当作 URL 写回 qB；qBittorrent 5.0+ 自管
    TrackerEntry 模型原样存储并回显（status=1 未联系、num_*= -1、
    url="Tracker({...})"）。写侧已修复（_qb_set_attr），本端点负责存量清理：
    以库内非法 scheme 的 tracker 行为清单，对 qB 下载器逐种子
    torrents_remove_trackers 后置 dr=1；Transmission 仅清理库内行
    （如需远端清理请先修复 TR 端条目后重跑同步）。

    注意：qBittorrent 5.0.0~5.0.3 的 WebAPI removeTrackers 存在已知 bug
    （5.0.4 修复），期间删除失败会计入 failed，请升级后重试。
    """
    # 1) SQL 粗过滤 + python 精滤，取库内污染行（含所属种子与下载器）
    # SQL 粗过滤排除合法 scheme 前缀（http/https/udp/ws/wss），python 侧
    # is_valid_tracker_url 精滤兜底（大小写变体等）；查询为纯字面量、无外部输入
    result = await db.execute(
        text(
            "SELECT t.tracker_id, t.tracker_url, ti.torrent_id, ti.downloader_id "
            "FROM tracker_info t JOIN torrent_info ti ON t.torrent_info_id = ti.info_id "
            "WHERE t.dr = 0 "
            "AND lower(t.tracker_url) NOT LIKE 'http%' "
            "AND lower(t.tracker_url) NOT LIKE 'udp%' "
            "AND lower(t.tracker_url) NOT LIKE 'ws%'"
        )
    )
    polluted_rows = [row for row in result.all() if not is_valid_tracker_url(str(row[1] or ""))]

    if downloader_id:
        polluted_rows = [row for row in polluted_rows if row[3] == downloader_id]

    if not polluted_rows:
        return CommonResponse(
            status="success",
            msg="未发现污染tracker",
            code="200",
            data={"dry_run": dry_run, "polluted_rows_total": 0, "by_downloader": []},
        )

    # 2) 按下载器分组
    dl_result = await db.execute(select(BtDownloaders).where(BtDownloaders.dr == 0))
    downloader_rows = {d.downloader_id: d for d in dl_result.scalars().all()}

    groups: Dict[str, Dict[str, Any]] = {}
    for tracker_id, tracker_url, torrent_id, row_dl_id in polluted_rows:
        group = groups.setdefault(
            row_dl_id,
            {"torrents": {}, "tracker_ids": [], "skipped_transmission": False},
        )
        group["tracker_ids"].append(tracker_id)
        group["torrents"].setdefault(str(torrent_id or ""), []).append(str(tracker_url))

    # 3) 执行清理（qB 远端 + DB；TR 仅 DB）
    try:
        downloader_vo_map = await _get_downloader_vo_map(req)
    except _DownloaderUnavailableError as e:
        logging.error(f"清理污染tracker失败: {str(e)}")
        return CommonResponse(status="error", msg=str(e), code="500", data={"reasonCode": e.reason_code})

    by_downloader: List[Dict[str, Any]] = []
    total_db_cleaned = 0
    total_removed_torrents = 0
    total_failed_torrents = 0
    skipped_transmission_rows = 0

    for row_dl_id, group in groups.items():
        downloader_row = downloader_rows.get(row_dl_id)
        nickname = getattr(downloader_row, "nickname", None) or row_dl_id
        entry: Dict[str, Any] = {
            "downloader_id": row_dl_id,
            "nickname": nickname,
            "downloader_type": (
                "qbittorrent"
                if getattr(downloader_row, "is_qbittorrent", False)
                else ("transmission" if getattr(downloader_row, "is_transmission", False) else "unknown")
            ),
            "torrents": len(group["torrents"]),
            "polluted_urls": len(group["tracker_ids"]),
            "removed_torrents": 0,
            "failed_torrents": 0,
            "db_rows_cleaned": 0,
            "note": "",
        }

        if downloader_row is None:
            entry["note"] = "下载器已删除，仅支持 dry_run 统计"
            skipped_transmission_rows += len(group["tracker_ids"])
            by_downloader.append(entry)
            continue

        if downloader_row.is_qbittorrent:
            cleaned_ids: List[str] = []
            if not dry_run:
                try:
                    downloader_vo = _require_downloader_vo(downloader_vo_map, row_dl_id)
                except Exception as vo_error:  # noqa: BLE001 下载器不可用不影响其它组
                    logging.error(f"清理污染tracker失败（下载器不可用） downloader_id={row_dl_id}: {str(vo_error)}")
                    entry["note"] = f"下载器不可用: {str(vo_error)}"
                    skipped_transmission_rows += len(group["tracker_ids"])
                    by_downloader.append(entry)
                    continue
                for torrent_id, urls in group["torrents"].items():
                    try:
                        await call_downloader_api(
                            row_dl_id,
                            DownloadLane.INTERACTIVE,
                            downloader_vo.client.torrents_remove_trackers,
                            kwargs={"torrent_hash": torrent_id, "urls": urls},
                            timeout=_QB_CALL_TIMEOUT,
                            operation="qb_cleanup_polluted_trackers_remove",
                        )
                        entry["removed_torrents"] += 1
                        total_removed_torrents += 1
                    except Exception as remove_error:  # noqa: BLE001 单种子失败不断整体
                        entry["failed_torrents"] += 1
                        total_failed_torrents += 1
                        logging.error(
                            f"清理污染tracker单种子失败 [downloader_id={row_dl_id}, torrent={torrent_id[:16]}]: "
                            f"{str(remove_error)}"
                        )
                # 远端删除成功的种子对应的库行置 dr=1（删除失败的种子保留行，
                # 靠下一轮同步 mark_removed 自愈兜底；仅当全部成功时才清理全部行）
                # failed_torrents 无法精确到 url：保守起见仅当全部成功时清理全部行，
                # 否则按成功比例跳过（失败种子行保留，靠下一轮同步 mark_removed 自愈兜底）
                if entry["failed_torrents"] == 0:
                    cleaned_ids = list(group["tracker_ids"])
                    entry["db_rows_cleaned"] = len(cleaned_ids)
                    total_db_cleaned += len(cleaned_ids)
                    for i in range(0, len(cleaned_ids), 500):
                        await db.execute(
                            text(
                                "update tracker_info set update_time=CURRENT_TIMESTAMP, dr=1 "
                                "where tracker_id in :ids"
                            ).bindparams(bindparam("ids", expanding=True)),
                            {"ids": cleaned_ids[i : i + 500]},
                        )
                    await db.commit()
            else:
                entry["note"] = "dry_run"
        elif downloader_row.is_transmission:
            # v1 不动 TR 远端（change_torrent 全量替换语义风险高），仅统计提示
            entry["note"] = "Transmission：请通过重设 tracker 或重跑同步自愈清理"
            skipped_transmission_rows += len(group["tracker_ids"])
        else:
            entry["note"] = "未知下载器类型，跳过"
            skipped_transmission_rows += len(group["tracker_ids"])

        by_downloader.append(entry)

    # 4) 审计（后台任务，单条汇总）
    audit_info = extract_audit_info_from_request(req) or {}
    background_tasks.add_task(
        _write_tracker_audit_log_async,
        operation_type=AuditOperationType.UPDATE_TRACKER,
        operator="admin",
        torrent_info_id=None,
        operation_detail={
            "operation": "cleanup_polluted_trackers",
            "downloader_id": downloader_id or "all",
            "dry_run": dry_run,
            "polluted_rows_total": len(polluted_rows),
            "removed_torrents": total_removed_torrents,
            "failed_torrents": total_failed_torrents,
            "db_rows_cleaned": total_db_cleaned,
        },
        downloader_id=downloader_id or None,
        operation_result=(AuditOperationResult.SUCCESS if total_failed_torrents == 0 else AuditOperationResult.PARTIAL),
        audit_info=audit_info,
    )

    msg = f"清理完成：污染行 {len(polluted_rows)}，涉及种子远端移除 {total_removed_torrents}，失败 {total_failed_torrents}，库内清理 {total_db_cleaned}"
    if dry_run:
        msg = f"统计完成（dry_run）：污染行 {len(polluted_rows)}"
    if total_failed_torrents > 0:
        msg += "；存在失败种子（qBittorrent 5.0.0~5.0.3 的 removeTrackers 有已知 bug，建议升级至 5.0.4+ 后重试）"

    return CommonResponse(
        status="success",
        msg=msg,
        code="200",
        data={
            "dry_run": dry_run,
            "polluted_rows_total": len(polluted_rows),
            "by_downloader": by_downloader,
            "removed_torrents": total_removed_torrents,
            "failed_torrents": total_failed_torrents,
            "db_rows_cleaned": total_db_cleaned,
            "skipped_transmission_rows": skipped_transmission_rows,
        },
    )

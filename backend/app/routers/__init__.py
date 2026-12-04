"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import fund_review, resource

# 固定业务路径在前，通用 /api/{module} 动态路由在后，避免被动态路径抢先匹配。
ROUTERS = [fund_review, resource]

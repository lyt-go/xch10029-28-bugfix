"""工程治理领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class EngineeringTreatService(BaseModuleService):
    MODULE = "engineering_treat"
    ENTITY = "治理工程"
    OPERATION_TERM = "批准立项"
    ACTION_HOLD = None
    LIST_FIELDS = ["关联隐患点", "工程编号", "工程类型", "承建单位", "工程进度", "投资金额", "监理单位", "开工日期", "备注说明"]
    REQUIRED_FIELDS = ["关联隐患点", "工程类型", "承建单位"]
    STATUS_ORDER = ["待立项", "施工中", "已竣工", "验收中", "已验收"]
    ACTION_RULES = {"批准立项": "施工中", "开工登记": "已竣工", "竣工登记": "验收中", "验收通过": "已验收"}
    NEGATIVE_ACTIONS = []

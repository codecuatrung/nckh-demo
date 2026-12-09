"""Mô hình phân quyền theo màn hình chức năng và vai trò (theo hướng LabMonitoring ADR-0011)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Screen:
    key: str
    name: str
    group: str
    icon: str
    route: str | None = None


# Màn hình xem (có route trên giao diện) và quyền thao tác (không có route).
SCREENS: tuple[Screen, ...] = (
    Screen("overview", "Tổng quan kho", "Theo dõi kho", "bi-speedometer2", "overview"),
    Screen("lots", "Vật tư và lô", "Theo dõi kho", "bi-box-seam", "lots"),
    Screen("expiry", "Cảnh báo hạn dùng", "Theo dõi kho", "bi-hourglass-split", "expiry"),
    Screen("forecast", "Dự báo nhu cầu", "Lập kế hoạch", "bi-graph-up-arrow", "forecast"),
    Screen("orders", "Gợi ý nhập hàng", "Lập kế hoạch", "bi-cart-check", "orders"),
    Screen("simulation", "Mô phỏng A/B/C", "Lập kế hoạch", "bi-diagram-3", "simulation"),
    Screen("evaluation", "Kiểm định", "Lập kế hoạch", "bi-bullseye", "evaluation"),
    Screen("sensitivity", "Phân tích độ nhạy", "Lập kế hoạch", "bi-sliders2-vertical", "sensitivity"),
    Screen("usability", "Thử nghiệm & SUS", "Đánh giá", "bi-clipboard2-check", "usability"),
    Screen("input", "Dữ liệu đầu vào", "Dữ liệu", "bi-cloud-arrow-up", "input"),
    Screen("settings", "Cấu hình", "Dữ liệu", "bi-sliders", "settings"),
    Screen("datasets.manage", "Quản lý bộ dữ liệu", "Quản trị", "bi-database-gear", "datasets"),
    Screen("users.manage", "Người dùng", "Quản trị", "bi-people", "users"),
    Screen("roles.view", "Vai trò & quyền", "Quản trị", "bi-shield-lock", "roles"),
    Screen("audit.view", "Nhật ký hệ thống", "Quản trị", "bi-journal-text", "audit-logs"),
    Screen("orders.approve", "Lưu quyết định nhập hàng", "Thao tác", "bi-check2-square"),
    Screen("research.run", "Lưu hồ sơ phân tích", "Thao tác", "bi-save"),
)

VIEW_SCREENS = frozenset(
    {"overview", "lots", "expiry", "forecast", "orders", "simulation", "evaluation", "sensitivity", "usability", "input", "settings"}
)

ROLES: dict[str, dict] = {
    "admin": {
        "name": "Quản trị hệ thống",
        "description": "Toàn quyền, gồm quản lý người dùng và tra cứu nhật ký.",
        "permissions": frozenset(screen.key for screen in SCREENS),
    },
    "editor": {
        "name": "Thủ kho / Biên tập",
        "description": "Nạp và chỉnh dữ liệu, lưu quyết định nhập hàng và hồ sơ phân tích.",
        "permissions": VIEW_SCREENS | {"datasets.manage", "orders.approve", "research.run", "audit.view"},
    },
    "viewer": {
        "name": "Người xem",
        "description": "Chỉ xem số liệu, dự báo và cảnh báo.",
        "permissions": VIEW_SCREENS,
    },
}


def permissions_for(role: str) -> frozenset[str]:
    return ROLES.get(role, {"permissions": frozenset()})["permissions"]


def is_valid_role(role: str) -> bool:
    return role in ROLES


def catalog() -> dict:
    return {
        "screens": [screen.__dict__ for screen in SCREENS],
        "roles": [
            {"key": key, "name": value["name"], "description": value["description"],
             "permissions": sorted(value["permissions"])}
            for key, value in ROLES.items()
        ],
    }

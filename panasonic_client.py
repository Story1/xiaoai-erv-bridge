"""松下智能家电（中国大陆）云端客户端 —— 仅用 Python 标准库实现。

协议来源：社区开源项目 dkong5ssss/panasonic_smart_china_erv (MIT)，
本文件只重写了网络层（urllib 替代 aiohttp），协议字段表放在 panasonic_const.py。

注意：松下账号是单会话风格。本程序运行期间会占用一个云端会话，
手机 App 重新登录可能把本程序踢下线；程序会在下一次请求失败时自动重登。
"""
from __future__ import annotations

import hashlib
import json
import re
import ssl
import time
import urllib.error
import urllib.request
from copy import deepcopy
from typing import Any
from urllib.parse import quote

import panasonic_const as C

BASE = "https://app.psmartcloud.com/App/"
URL_GET_TOKEN = BASE + "UsrGetToken"
URL_LOGIN = BASE + "UsrLogin"
URL_GET_DEV = BASE + "UsrGetBindDevInfo"

AUTH_ERROR_CODES = C.AUTH_ERROR_CODES
# 上游常量表里的键名是 SUPPORTED_ERV_SUBTYPES，语义上就是协议表。
SUPPORTED_ERV_PROTOCOLS = C.SUPPORTED_ERV_SUBTYPES
HEX128 = re.compile(r"^[0-9a-fA-F]{128}$")

# 探测顺序：ZDP2C 系列通常是 LD6C；其余按社区验证过的协议依次尝试。
PROTOBE_ORDER = [
    "LD6C",
    "MIDERV",
    "SMALLERV",
    "DCERV",
    "NEWDCERV",
    "LD5C",
    "CABINET",
    "ERV",
]

HEADERS_BASE = {
    "Content-Type": "application/json",
    "User-Agent": "SmartApp",
    "Accept": "application/json",
}


class PanasonicError(RuntimeError):
    """松下云端请求失败。"""


def _md5_upper(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest().upper()


def _post(url: str, payload: dict, headers: dict, timeout: int = 12) -> dict:
    """POST JSON，容忍松下云的自签名证书。"""
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    ctx = ssl._create_unverified_context()
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            raw = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise PanasonicError(f"HTTP {exc.code} {url}: {detail}") from exc
    except Exception as exc:  # noqa: BLE001
        raise PanasonicError(f"请求 {url} 失败: {exc}") from exc
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise PanasonicError(f"响应不是 JSON: {raw[:200]}") from exc


def _response_error(data: dict) -> str:
    code = data.get("errorCode")
    if code not in (None, ""):
        return str(code)
    error = data.get("error")
    if isinstance(error, dict) and error.get("code") not in (None, ""):
        return str(error["code"])
    return ""


def _as_dict(value: Any) -> dict:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


def _find_128hex(value: Any) -> str | None:
    if isinstance(value, str):
        return value if HEX128.fullmatch(value) else None
    if isinstance(value, dict):
        for key in ("token", "devToken", "deviceToken", "accessToken"):
            found = _find_128hex(value.get(key))
            if found:
                return found
        for nested in value.values():
            found = _find_128hex(nested)
            if found:
                return found
    if isinstance(value, list):
        for nested in value:
            found = _find_128hex(nested)
            if found:
                return found
    return None


def generate_token(source: str) -> str | None:
    """复刻松下前端 JS 的 token 生成逻辑。"""
    parts = str(source).split("_")
    if len(parts) != 3:
        return None
    mac, category, suffix = parts[0].upper(), parts[1].upper(), parts[2]
    if len(mac) < 6:
        return None
    stoken = f"{mac[6:]}_{category}_{mac[:6]}"
    inner = hashlib.sha512(stoken.encode("utf-8")).hexdigest()
    return hashlib.sha512(f"{inner}_{suffix}".encode("utf-8")).hexdigest()


class PanasonicCloud:
    def __init__(self, username: str, password: str, model_hint: str = "35ZDP2C"):
        self.username = username
        self.password = password
        self.model_hint = (model_hint or "").upper()
        self.usr_id: str | None = None
        self.ssid: str | None = None
        self.family_id: str | None = None
        self.real_family_id: str | None = None
        self.devices: dict[str, dict] = {}
        self.logged_in_at = 0.0

    # ---------- 会话 ----------
    def login(self) -> None:
        data = _post(
            URL_GET_TOKEN,
            {"id": 1, "uiVersion": 4.0, "params": {"usrId": self.username}},
            HEADERS_BASE,
        )
        if "results" not in data or "token" not in data["results"]:
            raise PanasonicError(f"获取 token 失败: {str(data)[:300]}")

        first = _md5_upper(self.password)
        second = _md5_upper(first + self.username)
        final = _md5_upper(second + data["results"]["token"])

        login_data = _post(
            URL_LOGIN,
            {
                "id": 2,
                "uiVersion": 4.0,
                "params": {
                    "telId": "00:00:00:00:00:00",
                    "checkFailCount": 0,
                    "usrId": self.username,
                    "pwd": final,
                },
            },
            HEADERS_BASE,
        )
        if "results" not in login_data:
            raise PanasonicError(f"登录失败: {str(login_data)[:300]}")
        result = login_data["results"]
        self.usr_id = result["usrId"]
        self.ssid = result["ssId"]
        self.family_id = result.get("familyId")
        self.real_family_id = result.get("realFamilyId")

        headers = dict(HEADERS_BASE, Cookie=f"SSID={self.ssid}")
        dev_data = _post(
            URL_GET_DEV,
            {
                "id": 3,
                "uiVersion": 4.0,
                "params": {
                    "realFamilyId": self.real_family_id,
                    "familyId": self.family_id,
                    "usrId": self.usr_id,
                },
            },
            headers,
        )
        devices: dict[str, dict] = {}
        for dev in (dev_data.get("results") or {}).get("devList", []):
            device_id = dev.get("deviceId")
            if device_id:
                devices[str(device_id)] = _as_dict(dev.get("params"))
        self.devices = devices
        self.logged_in_at = time.time()

    def ensure_login(self) -> None:
        if not self.ssid:
            self.login()

    def _headers(self, *, use_xtoken: bool = False, protocol: dict | None = None,
                 device_id: str = "", device_name: str = "", dev_type: str = "") -> dict:
        self.ensure_login()
        headers = dict(HEADERS_BASE, Cookie=f"SSID={self.ssid}")
        if use_xtoken:
            headers["xtoken"] = f"SSID={self.ssid}"
        if protocol and protocol.get("referer_template"):
            dev_type = str(dev_type or protocol.get("devSubTypeId") or "CABINET").upper()
            headers["Referer"] = protocol["referer_template"].format(
                dev_type=dev_type,
                device_id=quote(str(device_id), safe=""),
                usr_id=quote(str(self.usr_id or ""), safe=""),
                ssid=quote(str(self.ssid or ""), safe=""),
                device_name=quote(str(device_name), safe=""),
            )
        return headers

    # ---------- 设备 ----------
    @staticmethod
    def _device_label(info: dict) -> str:
        for key in ("deviceName", "devName", "name", "deviceAlias"):
            if info.get(key):
                return str(info[key])
        return ""

    def candidates(self) -> list[dict]:
        """返回可能是新风的设备，按与 35ZDP2C 的匹配度排序。"""
        result = []
        for device_id, info in self.devices.items():
            subtype = str(info.get("devSubTypeId") or "").upper()
            category = str(info.get("category") or info.get("devType") or "")
            label = self._device_label(info)
            blob = f"{device_id} {label} {subtype} {info.get('productId', '')}".upper()
            score = 0
            if self.model_hint and self.model_hint in blob:
                score += 100
            elif "ZDP2C" in blob:
                score += 40
            if category in ("0800", "0850"):
                score += 10
            if any(subtype.startswith(p) for p in C.SUPPORTED_ERV_DEVICE_HINTS):
                score += 5
            if "ERV" in blob or "新风" in label:
                score += 2
            result.append({
                "device_id": device_id,
                "info": info,
                "label": label or device_id,
                "subtype": subtype,
                "category": category,
                "score": score,
            })
        return sorted(result, key=lambda item: (-item["score"], item["device_id"]))

    def resolve_token(self, device_id: str, override: str | None = None) -> str:
        if override:
            return override
        info = self.devices.get(device_id, {})
        found = _find_128hex(info)
        if found:
            return found
        for source in (self._device_label(info), device_id):
            token = generate_token(source)
            if token:
                return token
        raise PanasonicError(f"无法为设备 {device_id} 生成 token，请在配置里填 device_token_override")

    def _status_payload(self, device_id: str, token: str, protocol: dict) -> dict:
        if protocol.get("status_identity_top_level"):
            return {
                "id": protocol.get("status_request_id", 2),
                "usrId": self.usr_id,
                "deviceId": device_id,
                "token": token,
            }
        payload = {
            "id": protocol.get("status_request_id", 2),
            "params": {
                "token": token,
                "deviceId": device_id,
                "usrId": self.usr_id,
            },
        }
        if protocol.get("status_ui_version") is not None:
            payload["uiVersion"] = protocol["status_ui_version"]
        return payload

    def probe_protocol(self, device_id: str, token: str,
                       subtype_hint: str = "") -> str:
        """调用各候选 GET 端点，用字段签名挑出真实协议。"""
        self.ensure_login()
        names: list[str] = []
        if subtype_hint:
            for name in PROTOBE_ORDER:
                if name.startswith(subtype_hint.upper().split("-")[0]):
                    names.append(name)
        names += [name for name in PROTOBE_ORDER if name not in names]

        best_name, best_score = "", 0
        for name in names:
            protocol = SUPPORTED_ERV_PROTOCOLS.get(name)
            if not protocol:
                continue
            try:
                headers = self._headers(
                    use_xtoken=bool(protocol.get("use_xtoken_header")),
                    protocol=protocol,
                    device_id=device_id,
                    device_name=self._device_label(self.devices.get(device_id, {})),
                    dev_type=subtype_hint,
                )
                data = _post(protocol["get_url"],
                             self._status_payload(device_id, token, protocol), headers)
            except PanasonicError:
                continue
            results = data.get("results")
            if not isinstance(results, dict):
                continue
            keys = set(results)
            signature = protocol.get("signature_keys") or ()
            score = len(keys & set(signature))
            if "runSta" in keys:
                score += 1
            if score > best_score:
                best_name, best_score = name, score
        if best_name:
            return best_name
        # 探测不到时按子类型兜底，ZDP2C 默认 LD6C。
        upper = subtype_hint.upper()
        if "LD6C" in upper or "ZDP2C" in upper:
            return "LD6C"
        return "MIDERV"

    # ---------- 读写 ----------
    def get_status(self, device_id: str, token: str, protocol_name: str) -> dict:
        self.ensure_login()
        protocol = SUPPORTED_ERV_PROTOCOLS[protocol_name]
        headers = self._headers(
            use_xtoken=bool(protocol.get("use_xtoken_header")),
            protocol=protocol,
            device_id=device_id,
            device_name=self._device_label(self.devices.get(device_id, {})),
            dev_type=str(self.devices.get(device_id, {}).get("devSubTypeId") or ""),
        )
        data = _post(protocol["get_url"],
                     self._status_payload(device_id, token, protocol), headers)
        code = _response_error(data)
        if code in AUTH_ERROR_CODES:
            self.login()
            return self.get_status(device_id, token, protocol_name)
        results = data.get("results")
        if not isinstance(results, dict):
            raise PanasonicError(f"状态响应没有 results: {str(data)[:300]}")

        status_all = None
        if protocol.get("uses_status_all"):
            status_all = self._fetch_status_all(device_id)
        if status_all:
            field_map = protocol.get("status_all_field_map") or {}
            mapped = {field_map[k]: v for k, v in status_all.items() if k in field_map}
            merged = dict(results)
            merged.update(mapped)
            results = merged
        return results

    def _fetch_status_all(self, device_id: str) -> dict | None:
        headers = dict(HEADERS_BASE, Cookie=f"SSID={self.ssid}")
        data = _post(URL_GET_DEV, {
            "id": 3,
            "uiVersion": 4.0,
            "params": {
                "realFamilyId": self.real_family_id,
                "familyId": self.family_id,
                "usrId": self.usr_id,
            },
        }, headers)
        for dev in (data.get("results") or {}).get("devList", []):
            if str(dev.get("deviceId")) == str(device_id):
                raw = _as_dict(_as_dict(dev).get("params")).get("statusAll") or {}
                normalized = {}
                for key, value in _as_dict(raw).items():
                    try:
                        normalized[key] = int(value)
                    except (TypeError, ValueError):
                        normalized[key] = value
                return normalized
        return None

    def set_fields(self, device_id: str, token: str, protocol_name: str,
                   changes: dict, current_status: dict | None = None) -> dict:
        """向松下云下发控制字段（内部短名 runSta / airVo / runM）。"""
        self.ensure_login()
        protocol = SUPPORTED_ERV_PROTOCOLS[protocol_name]
        wire_changes = {}
        field_map = protocol.get("set_field_name_map") or {}
        for key, value in changes.items():
            wire_changes[field_map.get(key, key)] = value

        params = deepcopy(protocol.get("control_params") or {})
        if protocol.get("merge_current_status_for_control"):
            if current_status is None:
                current_status = self.get_status(device_id, token, protocol_name)
            params.update({
                k: v for k, v in current_status.items()
                if k in (protocol.get("default_params") or {})
            })
        params.update(wire_changes)

        if protocol.get("set_identity_top_level"):
            body = {
                "id": protocol.get("set_request_id", 1),
                "usrId": self.usr_id,
                "deviceId": device_id,
                "token": token,
                "params": {},
            }
        else:
            params["deviceId"] = device_id
            params["token"] = token
            params["usrId"] = self.usr_id
            body = {"id": protocol.get("set_request_id", 1), "params": {}}

        safe_keys = protocol.get("safe_control_keys") or []
        body["params"] = {k: params[k] for k in safe_keys if k in params}

        headers = self._headers(
            use_xtoken=bool(protocol.get("use_xtoken_header")),
            protocol=protocol,
            device_id=device_id,
            device_name=self._device_label(self.devices.get(device_id, {})),
            dev_type=str(self.devices.get(device_id, {}).get("devSubTypeId") or ""),
        )
        data = _post(protocol["set_url"], body, headers)
        code = _response_error(data)
        if code in AUTH_ERROR_CODES:
            self.login()
            return self.set_fields(device_id, token, protocol_name, changes,
                                   current_status)
        if code and code != "0":
            raise PanasonicError(f"控制失败: {str(data)[:300]}")
        return data

    @staticmethod
    def air_volume_steps(protocol_name: str) -> list[int]:
        return list(SUPPORTED_ERV_PROTOCOLS[protocol_name].get("air_volume_steps") or [])

    @staticmethod
    def air_volume_label(protocol_name: str, value: int) -> str:
        if protocol_name == "LD6C":
            return {0: "静音", 1: "低", 2: "高"}.get(value, str(value))
        steps = PanasonicCloud.air_volume_steps(protocol_name)
        index = steps.index(value) + 1 if value in steps else value
        return f"{index}档"

    @staticmethod
    def int_value(status: dict, key: str, default: int | None = None) -> int | None:
        try:
            return int(status[key])
        except (KeyError, TypeError, ValueError):
            return default

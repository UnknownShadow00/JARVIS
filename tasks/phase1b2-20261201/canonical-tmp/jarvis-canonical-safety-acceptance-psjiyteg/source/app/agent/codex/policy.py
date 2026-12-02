"""Only fixed reason codes and schema-selected numerical telemetry may leave this layer."""
import json
from pathlib import Path

SCHEMA_DIR = Path(__file__).with_name("schema")
ACCOUNT = json.loads((SCHEMA_DIR / "GetAccountResponse.json").read_bytes())
QUOTA = json.loads((SCHEMA_DIR / "GetAccountRateLimitsResponse.json").read_bytes())
ACCOUNT_UPDATED = json.loads((SCHEMA_DIR / "AccountUpdatedNotification.json").read_bytes())
PLANS = set(ACCOUNT["definitions"]["PlanType"]["enum"]) - {"free", "unknown"}
DENIALS = set(QUOTA["definitions"]["RateLimitReachedType"]["enum"])


class Stop(Exception):
    def __init__(self, category, reason):
        self.category = category
        self.reason = reason
        super().__init__(reason)


def require(ok, category, reason):
    if not ok:
        raise Stop(category, reason)


def conforms(value, schema, root):
    """Validate the constructs in the two bundled 0.171.0 response schemas."""
    if "$ref" in schema:
        return conforms(value, root["definitions"][schema["$ref"].rsplit("/", 1)[1]], root)
    for key, predicate in (("allOf", all), ("anyOf", any), ("oneOf", lambda a: sum(a) == 1)):
        if key in schema and not predicate(conforms(value, s, root) for s in schema[key]):
            return False
    kind = {dict: "object", list: "array", int: "integer", bool: "boolean",
            str: "string", type(None): "null"}.get(type(value))
    allowed = schema.get("type")
    if allowed and kind not in (allowed if isinstance(allowed, list) else [allowed]):
        return False
    if "enum" in schema and value not in schema["enum"]:
        return False
    if kind == "integer" and schema.get("format") in ("int32", "int64"):
        bits = int(schema["format"][3:]) - 1
        if not -(2**bits) <= value < 2**bits:
            return False
    if kind == "object":
        if any(k not in value for k in schema.get("required", [])):
            return False
        props = schema.get("properties", {})
        for k, v in value.items():
            rule = props.get(k, schema.get("additionalProperties", True))
            if rule is False or isinstance(rule, dict) and not conforms(v, rule, root):
                return False
    if kind == "array" and "items" in schema:
        return all(conforms(v, schema["items"], root) for v in value)
    return True


def subscription(response):
    require(conforms(response, ACCOUNT, ACCOUNT), "protocol", "malformed_account")
    account = response.get("account") or {}
    require(account.get("type") == "chatgpt" and response["requiresOpenaiAuth"] is True,
            "authentication", "chatgpt_login_required")
    plan = account.get("planType")
    require(plan in PLANS, "entitlement", "subscription_required")
    return plan


class AccountState:
    """Per-process observations only. The backend compares the verified owner and workspace in memory."""

    MAX_EXTRA_CHECKS = 3
    MAX_NOTIFICATIONS = 24

    def __init__(self):
        self.generation = 0
        self.verified_generation = None
        self.extra_checks = 0
        self.problem = None
        self.plan = None
        self.notice_plan = None
        self.owner = None
        self.workspace = None
        self.workspace_name = None

    def updated(self, params):
        # The wire may currently be awaiting a different RPC. Only invalidate here.
        self.generation += 1
        if self.problem:
            return
        if self.generation > self.MAX_NOTIFICATIONS:
            self.problem = Stop("authentication", "account_updates_unstable")
        elif not conforms(params, ACCOUNT_UPDATED, ACCOUNT_UPDATED):
            self.problem = Stop("protocol", "malformed_account_update")
        elif "authMode" in params and params["authMode"] != "chatgpt":
            self.problem = Stop("authentication", "chatgpt_login_required")
        elif params.get("planType") is not None:
            plan = params["planType"]
            if plan not in PLANS or self.plan not in (None, plan) or self.notice_plan not in (None, plan):
                self.problem = Stop("entitlement", "subscription_plan_conflict")
            else:
                self.notice_plan = plan

    def limits_updated(self, params):
        # Sparse usage events can revoke permission at any time, including startup.
        if self.problem:
            return
        try:
            snapshot = params.get("rateLimits") if isinstance(params, dict) else None
            require(isinstance(snapshot, dict), "protocol", "malformed_quota_update")
            if self.plan is None:
                deny_if_exhausted(snapshot)
            else:
                inspect_snapshot(snapshot, self.plan)
        except Stop as exc:
            self.problem = exc

    def check_problem(self):
        if self.problem:
            raise self.problem

    def repeat(self):
        self.extra_checks += 1
        require(self.extra_checks <= self.MAX_EXTRA_CHECKS, "authentication", "account_updates_unstable")

    @staticmethod
    def bind(previous, current):
        if current is None:
            return previous
        require(type(current) is str and current.strip() and current == current.strip(),
                "authentication", "account_identity_unverified")
        require(previous in (None, current), "authentication", "account_changed")
        return current

    def observe_account(self, response):
        plan = subscription(response)
        require(self.plan in (None, plan) and self.notice_plan in (None, plan),
                "entitlement", "subscription_plan_conflict")
        self.plan = plan
        self.owner = self.bind(self.owner, response.get("userId"))
        self.workspace_name = self.bind(self.workspace_name, response["account"].get("workspaceName"))
        return response.get("userId") is not None

    def observe_quota(self, response):
        windows = quota(response, self.plan)
        self.workspace = self.bind(self.workspace, response.get("accountId"))
        return windows, response.get("accountId") is not None


def deny_if_exhausted(snapshot):
    """An explicit denial takes precedence even if a different field is malformed."""
    if not isinstance(snapshot, dict):
        return
    require(snapshot.get("spendControlReached") is not True, "denied", "spend_control")
    reached = snapshot.get("rateLimitReachedType")
    if isinstance(reached, str) and reached in DENIALS:
        raise Stop("denied", reached)
    for key in ("primary", "secondary"):
        window = snapshot.get(key)
        used = window.get("usedPercent") if isinstance(window, dict) else None
        require(type(used) is not int or used < 100, "denied", "window_exhausted")
    individual = snapshot.get("individualLimit")
    remaining = individual.get("remainingPercent") if isinstance(individual, dict) else None
    require(type(remaining) is not int or remaining > 0, "denied", "individual_limit")


def inspect_snapshot(snapshot, plan):
    deny_if_exhausted(snapshot)
    if not isinstance(snapshot, dict):
        return
    for key in ("primary", "secondary"):
        window = snapshot.get(key)
        if isinstance(window, dict):
            used = window.get("usedPercent")
            require(type(used) is not int or used >= 0, "protocol", "malformed_window")
    individual = snapshot.get("individualLimit")
    if isinstance(individual, dict):
        remaining = individual.get("remainingPercent")
        require(type(remaining) is not int or remaining <= 100, "protocol", "malformed_limit")
    reported_plan = snapshot.get("planType")
    if reported_plan is not None:
        require(reported_plan == plan, "entitlement", "subscription_plan_conflict")


def quota(response, plan):
    require(isinstance(response, dict), "protocol", "malformed_quota")
    allowed = response.get("ordinaryUsageAllowed")
    require(allowed is not False, "denied", "ordinary_usage_denied")
    main = response.get("rateLimits")
    buckets = response.get("rateLimitsByLimitId")
    snapshots = [main] + (list(buckets.values()) if isinstance(buckets, dict) else [])
    # Denials in any bucket take priority over malformed telemetry in another bucket.
    for snapshot in snapshots:
        deny_if_exhausted(snapshot)
    for snapshot in snapshots:
        inspect_snapshot(snapshot, plan)
    require(conforms(response, QUOTA, QUOTA), "protocol", "malformed_quota")
    require(allowed is True, "unavailable", "included_usage_unknown")
    return {k: {field: main[k][field] for field in ("usedPercent", "windowDurationMins", "resetsAt")
                if main[k].get(field) is not None}
            for k in ("primary", "secondary") if main.get(k) is not None}


def rpc_error(error):
    # Never pass provider messages, arbitrary data, IDs or field names to a journal.
    data = error.get("data") if isinstance(error, dict) else None
    info = data.get("codexErrorInfo") if isinstance(data, dict) else None
    return provider_error(info, "provider_rpc_error")


def provider_error(info, fallback="provider_failure"):
    if isinstance(info, str):
        if info == "unauthorized":
            return Stop("authentication", "provider_unauthorized")
        if info in ("usageLimitExceeded", "rateLimitExceeded", "sessionBudgetExceeded"):
            return Stop("denied", "provider_usage_denied")
        if info in ("modelNotFound", "inferenceHookDenied", "policyCapacityUnavailable"):
            return Stop("entitlement", "provider_restriction")
    if isinstance(info, dict) and len(info) == 1:
        for key in ("httpConnectionFailed", "responseStreamConnectionFailed",
                    "responseStreamDisconnected", "responseTooManyFailedAttempts"):
            detail = info.get(key)
            if isinstance(detail, dict):
                status = detail.get("httpStatusCode")
                for code, category, reason in ((401, "authentication", "provider_unauthorized"),
                                               (403, "entitlement", "provider_restriction"),
                                               (429, "denied", "provider_usage_denied")):
                    if status == code:
                        return Stop(category, reason)
    return Stop("unavailable", fallback)


def require_reserve(response, reserve):
    """Apply an owner-selected admission floor to each available limiting window."""
    require(type(reserve) is int and 1 <= reserve < 100, "unavailable", "personal_reserve_required")
    main = response.get("rateLimits")
    buckets = response.get("rateLimitsByLimitId") or {}
    require(isinstance(main, dict) and isinstance(buckets, dict), "unavailable", "personal_reserve_unknown")
    for snapshot in [main, *buckets.values()]:
        require(isinstance(snapshot, dict), "unavailable", "personal_reserve_unknown")
        windows = [snapshot[k] for k in ("primary", "secondary") if snapshot.get(k) is not None]
        remaining = []
        for window in windows:
            used = window.get("usedPercent") if isinstance(window, dict) else None
            require(type(used) is int and 0 <= used <= 100, "unavailable", "personal_reserve_unknown")
            remaining.append(100 - used)
        if snapshot.get("individualLimit") is not None:
            value = snapshot["individualLimit"].get("remainingPercent")
            require(type(value) is int and 0 <= value <= 100, "unavailable", "personal_reserve_unknown")
            remaining.append(value)
        require(remaining, "unavailable", "personal_reserve_unknown")
        require(min(remaining) > reserve, "denied", "personal_reserve")

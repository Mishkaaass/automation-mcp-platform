"""Opt-in, two-replica support gateway with atomic Redis admission and replay.

This is a local distributed-systems lab, not Redis HA or production authentication.
Ticket writes stay in the existing single-host durable workshop.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import secrets

from flowops.support import (OllamaSelector, SupportError, SupportService, TOKEN_RE,
                             REQUEST_RE, factory)
from flowops.support_orders import ACCOUNTS, DemoOrders

# All clocks/lease decisions come from the same Redis primary. Expired leases
# cannot acknowledge a newer request. No untrusted question is a Redis key.
CREATE = """
local t = redis.call('TIME')
local now = tonumber(t[1])*1000 + math.floor(tonumber(t[2])/1000)
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now)
if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[2]) then return 0 end
if redis.call('EXISTS', KEYS[2]) ~= 0 then return 0 end
redis.call('SET', KEYS[2], ARGV[1], 'PX', ARGV[3])
redis.call('ZADD', KEYS[1], now+tonumber(ARGV[3]), KEYS[2])
return 1
"""
ADMIT = """
local t = redis.call('TIME')
local now = tonumber(t[1])*1000 + math.floor(tonumber(t[2])/1000)
local raw = redis.call('GET', KEYS[2])
if not raw then return {'missing'} end
local s = cjson.decode(raw)
local function save(ttl)
  redis.call('SET', KEYS[2], cjson.encode(s), 'PX', ttl)
  redis.call('ZADD', KEYS[1], now+ttl, KEYS[2])
end
local p = s.responses[ARGV[1]]
if p then
  if p.fingerprint ~= ARGV[2] then return {'conflict'} end
  save(math.max(tonumber(ARGV[4]), s.lease_until-now))
  return {'replay', p.reply}
end
if s.lease_until > now then return {'busy'} end
local recent = {}
for _,v in ipairs(s.arrivals) do
  if now-v < 60000 then table.insert(recent,v) end
end
if #recent >= tonumber(ARGV[6]) or s.count >= tonumber(ARGV[7]) then
  return {'limited'}
end
table.insert(recent,now)
s.arrivals = recent
s.lease = ARGV[3]
s.lease_until = now+tonumber(ARGV[5])
save(math.max(tonumber(ARGV[4]),tonumber(ARGV[5])+1000))
return {'claimed',s.account}
"""
FINISH = """
local t = redis.call('TIME')
local now = tonumber(t[1])*1000 + math.floor(tonumber(t[2])/1000)
local raw = redis.call('GET', KEYS[2])
if not raw then return 0 end
local s = cjson.decode(raw)
if s.lease ~= ARGV[1] or s.lease_until <= now then return 0 end
if ARGV[2] == 'ok' then
  s.responses[ARGV[3]] = {fingerprint=ARGV[4],reply=ARGV[5]}
  s.count = s.count + 1
end
s.lease = ''
s.lease_until = 0
redis.call('SET', KEYS[2], cjson.encode(s), 'PX', ARGV[6])
redis.call('ZADD', KEYS[1], now+tonumber(ARGV[6]), KEYS[2])
return 1
"""
COUNT = """
local t = redis.call('TIME')
local now = tonumber(t[1])*1000 + math.floor(tonumber(t[2])/1000)
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now)
return redis.call('ZCARD',KEYS[1])
"""
MODEL_SLOT = """
local t = redis.call('TIME')
local now = tonumber(t[1])*1000 + math.floor(tonumber(t[2])/1000)
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now)
if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[2]) then return 0 end
redis.call('ZADD', KEYS[1], now+tonumber(ARGV[3]), ARGV[1])
redis.call('PEXPIRE',KEYS[1],tonumber(ARGV[3])+1000)
return 1
"""


def fixture_codes(secret):
    if not isinstance(secret, str) or len(secret) < 32:
        raise ValueError("Use a random shared fixture secret of at least 32 characters")
    return {scope: base64.urlsafe_b64encode(hmac.new(
        secret.encode(), ("flowops/demo/v1/"+scope).encode(), hashlib.sha256
    ).digest()).decode().rstrip("=") for scope in ACCOUNTS}


def redis_client(password, port=16379):
    import redis
    if not isinstance(password, str) or len(password) < 32:
        raise ValueError("Redis requires a private random password")
    return redis.Redis(host="127.0.0.1", port=port, password=password, protocol=2,
                       decode_responses=True, socket_connect_timeout=2, socket_timeout=3,
                       retry_on_timeout=False, health_check_interval=10,
                       max_connections=128)


class RedisSupport(SupportService):
    def __init__(self, client, namespace, *, secret, selector=None, ttl=1800,
                 max_sessions=256, max_turns=64, rate=12, lease=120, model_slots=2,
                 order_client=None):
        if not re.fullmatch(r"[a-z0-9-]{8,64}", namespace):
            raise ValueError("Invalid private Redis namespace")
        if lease < 1 or ttl < 1:
            raise ValueError("Invalid lease or TTL")
        opts = {} if order_client is None else {"client": order_client}
        super().__init__(selector, ttl=ttl, max_sessions=max_sessions, max_turns=max_turns,
                         rate=rate, model_slots=model_slots,
                         orders=DemoOrders(codes=fixture_codes(secret), **opts))
        self.client = client
        self.prefix = "flowops:dist:v1:"+namespace+":"
        self.index = self.prefix+"sessions"
        self.model_index = self.prefix+"model-slots"
        self.circuit = self.prefix+"model-circuit"
        self.lease_ms = lease*1000
        self.global_model_slots = model_slots

    def _redis(self, method, *args, **kwargs):
        from redis.exceptions import RedisError
        try:
            return getattr(self.client, method)(*args, **kwargs)
        except RedisError:
            raise SupportError(503, "Shared session service unavailable. Retry the same request.") from None

    def new_session(self, account=None):
        if account is not None and account not in ACCOUNTS:
            raise SupportError(401, "Invalid demo account.")
        token = secrets.token_urlsafe(32)
        key = self.prefix+self.digest(token)
        raw = json.dumps({"account": account or "", "responses": {}, "arrivals": [],
                          "count": 0, "lease": "", "lease_until": 0})
        ok = self._redis("eval", CREATE, 2, self.index, key, raw,
                         self.max_sessions, self.ttl*1000)
        with self.lock:
            self.counts["sessions_created" if ok else "session_limit"] += 1
        if not ok:
            raise SupportError(429, "Session capacity reached.")
        return token

    def metrics(self):
        result = super().metrics()
        result["active_sessions"] = self._redis("eval", COUNT, 1, self.index)
        result["active_model_calls"] = self._redis("eval", COUNT, 1, self.model_index)
        result["session_backend"] = "redis"
        return result

    def _select(self, question, candidates):
        if self.selector is None:
            return candidates[:1], "knowledge_base"
        if self._redis("exists", self.circuit):
            return candidates[:1], "fallback_circuit"
        token = secrets.token_hex(16)
        if not self._redis("eval", MODEL_SLOT, 1, self.model_index, token,
                           self.global_model_slots, self.lease_ms):
            return candidates[:1], "fallback_busy"
        try:
            if self._redis("exists", self.circuit):
                return candidates[:1], "fallback_circuit"
            articles, mode = super()._select(question, candidates)
            if mode == "fallback_unavailable":
                self._redis("set", self.circuit, "open", ex=15)
            return articles, mode
        finally:
            self._redis("zrem", self.model_index, token)

    def ask(self, token, request_id, question):
        if not isinstance(token, str) or not TOKEN_RE.fullmatch(token):
            raise SupportError(401, "Invalid or expired session.")
        if not isinstance(request_id, str) or not REQUEST_RE.fullmatch(request_id):
            raise SupportError(422, "Invalid request ID.")
        if not isinstance(question, str) or not 1 <= len(question.strip()) <= 1000 or len(question) > 1000:
            raise SupportError(422, "Question must contain 1-1000 characters.")
        question = question.strip()
        fingerprint = self.digest(question)
        key = self.prefix+self.digest(token)
        lease = secrets.token_hex(16)
        result = self._redis("eval", ADMIT, 2, self.index, key, request_id, fingerprint,
                             lease, self.ttl*1000, self.lease_ms, self.rate, self.max_turns)
        mode = result[0]
        if mode == "replay":
            with self.lock:
                self.counts["replays"] += 1
            return json.loads(result[1])
        failures = {"missing": (401, "Invalid or expired session."),
                    "conflict": (409, "Request ID already used for different input."),
                    "busy": (409, "A message is already being processed. Retry this request."),
                    "limited": (429, "Session message limit reached.")}
        if mode in failures:
            with self.lock:
                counter = {"conflict": "conflicts", "busy": "session_busy", "limited": "rate_limited"}.get(mode)
                if counter:
                    self.counts[counter] += 1
            raise SupportError(*failures[mode])
        if mode != "claimed":
            raise SupportError(503, "Invalid shared admission state.")
        try:
            answer = self._answer(result[1] or None, request_id, question)
        except BaseException:
            self._redis("eval", FINISH, 2, self.index, key, lease, "error",
                        request_id, fingerprint, "", self.ttl*1000)
            raise
        if not self._redis("eval", FINISH, 2, self.index, key, lease, "ok",
                           request_id, fingerprint, json.dumps(answer), self.ttl*1000):
            raise SupportError(503, "Shared lease expired. Retry the same request.")
        with self.lock:
            self.counts["answered"] += 1
            self.counts[answer["mode"]] += 1
            if answer["handoff"]:
                self.counts["handoffs"] += 1
        return answer


def main():
    import uvicorn
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, choices=(18087, 18089), required=True)
    parser.add_argument("--model", help="Installed local Ollama model")
    parser.add_argument("--show-codes", action="store_true")
    args = parser.parse_args()
    service = RedisSupport(redis_client(os.environ["FLOWOPS_REDIS_PASSWORD"]),
                           os.environ["FLOWOPS_REDIS_NAMESPACE"],
                           secret=os.environ["FLOWOPS_DEMO_SECRET"],
                           selector=OllamaSelector(args.model) if args.model else None)
    service.client.ping()
    if args.show_codes:
        for scope, code in service.orders.codes.items():
            print(f"{ACCOUNTS[scope].label}: {code}", flush=True)
    uvicorn.run(factory(service, listen_port=args.port), host="127.0.0.1",
                port=args.port, limit_concurrency=128, timeout_keep_alive=5,
                access_log=False, proxy_headers=False)


if __name__ == "__main__":
    main()

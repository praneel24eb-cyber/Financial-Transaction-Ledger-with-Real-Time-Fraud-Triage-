"""One-hour, event-time velocity with atomic deduplication and bounded retention."""
import time
import threading
import redis
from redis.backoff import NoBackoff
from redis.retry import Retry
from backend.app.config import settings

class RedisRepository:
    def __init__(self):
        self._client = None
        self._memory_counters = {}
        self._memory_sets = {}
        self._lock = threading.Lock()

    @property
    def client(self):
        if self._client is None:
            self._client = redis.Redis(host=settings.REDIS_HOST, port=settings.REDIS_PORT,
                decode_responses=True, socket_timeout=1, socket_connect_timeout=1,
                retry=Retry(NoBackoff(), retries=0))
        return self._client

    def key(self, name):
        return f"{settings.REDIS_NAMESPACE}:{name}"

    def increment_velocity(self, account_id, window_seconds=3600, txn_id=None, occurred_at=None):
        now=time.time()
        timestamp=now if occurred_at is None else float(occurred_at)
        if txn_id is None:
            raise ValueError("Velocity events require a transaction ID")
        if settings.AUXILIARY_MODE == "memory":
            with self._lock:
                events=self._memory_counters.setdefault(account_id,{})
                events={key:value for key,value in events.items() if now-window_seconds < value <= now}
                if now-window_seconds < timestamp <= now:
                    events.setdefault(str(txn_id),timestamp)
                self._memory_counters[account_id]=events
                return len(events)
        script="""
        redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', ARGV[1])
        if tonumber(ARGV[2]) > tonumber(ARGV[1]) and tonumber(ARGV[2]) <= tonumber(ARGV[5]) then
            redis.call('ZADD', KEYS[1], 'NX', ARGV[2], ARGV[3])
        end
        redis.call('EXPIRE', KEYS[1], ARGV[4])
        return redis.call('ZCARD', KEYS[1])
        """
        return int(self.client.eval(script,1,self.key(f"velocity:{account_id}"),
            now-window_seconds,timestamp,str(txn_id),window_seconds*2,now))

    def get_velocity(self,account_id,window_seconds=3600):
        cutoff=time.time()-window_seconds
        now=time.time()
        if settings.AUXILIARY_MODE == "memory":
            with self._lock:
                events=self._memory_counters.get(account_id,{})
                events={key:value for key,value in events.items() if cutoff < value <= now}
                self._memory_counters[account_id]=events
                return len(events)
        return int(self.client.zcount(self.key(f"velocity:{account_id}"),f"({cutoff}",now))

    def _recent(self,kind,account_id,item_id,write=False):
        key=self.key(f"{kind}:recent:{account_id}")
        if settings.AUXILIARY_MODE == "memory":
            with self._lock:
                now=time.time()
                values={k:v for k,v in self._memory_sets.get(key,{}).items() if v > now-86400}
                if write:
                    values[str(item_id)]=now
                self._memory_sets[key]=values
                return str(item_id) in values
        if write:
            with self.client.pipeline(transaction=True) as pipe:
                pipe.sadd(key,item_id)
                pipe.expire(key,86400)
                pipe.execute()
            return True
        return bool(self.client.sismember(key,item_id))

    def add_recent_device(self,account_id,device_id):
        return self._recent("device",account_id,device_id,True)
    def is_known_device(self,account_id,device_id):
        return self._recent("device",account_id,device_id)
    def add_recent_merchant(self,account_id,merchant_id):
        return self._recent("merchant",account_id,merchant_id,True)
    def is_known_merchant(self,account_id,merchant_id):
        return self._recent("merchant",account_id,merchant_id)
    def ping(self):
        return bool(self.client.ping())

redis_repo=RedisRepository()
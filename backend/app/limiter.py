import asyncio, time, uuid
from collections import defaultdict, deque

class LocalLimiter:
    """Single-process development limiter; never use across multiple workers."""
    def __init__(self,limit=28,window=60):
        self.limit=limit; self.window=window; self.events=defaultdict(deque); self.cooldowns={}; self.lock=asyncio.Lock()
    async def acquire(self,key):
        while True:
            async with self.lock:
                now=time.monotonic(); q=self.events[key]
                while q and q[0]<=now-self.window: q.popleft()
                delay=max(0,self.cooldowns.get(key,0)-now)
                if len(q)>=self.limit: delay=max(delay,q[0]+self.window-now)
                if delay<=0: q.append(now); return
            await asyncio.sleep(max(.001,delay))
    async def ping(self): return True
    async def cooldown(self,key,seconds):
        async with self.lock: self.cooldowns[key]=max(self.cooldowns.get(key,0),time.monotonic()+seconds)

ACQUIRE='''
local t=redis.call('TIME'); local now=t[1]*1000+math.floor(t[2]/1000)
local cd=tonumber(redis.call('GET',KEYS[2]) or '0'); if cd>now then return cd-now end
redis.call('ZREMRANGEBYSCORE',KEYS[1],'-inf',now-60000)
if redis.call('ZCARD',KEYS[1])<tonumber(ARGV[1]) then
 redis.call('ZADD',KEYS[1],now,ARGV[2]); redis.call('PEXPIRE',KEYS[1],61000); return 0
end
local first=redis.call('ZRANGE',KEYS[1],0,0,'WITHSCORES'); return math.max(1,tonumber(first[2])+60000-now)
'''
COOLDOWN='''
local t=redis.call('TIME'); local now=t[1]*1000+math.floor(t[2]/1000)
local target=now+tonumber(ARGV[1]); local old=tonumber(redis.call('GET',KEYS[1]) or '0')
if target>old then redis.call('PSETEX',KEYS[1],math.max(1,target-now),target) end
return 1
'''
class RedisLimiter:
    def __init__(self,url,limit=28):
        from redis.asyncio import Redis
        self.redis=Redis.from_url(url,socket_timeout=5,socket_connect_timeout=5); self.limit=limit
    async def acquire(self,key):
        prefix='ndr:rate:{'+key+'}'
        while True:
            delay=await self.redis.eval(ACQUIRE,2,prefix,prefix+':cooldown',self.limit,str(uuid.uuid4()))
            if delay==0: return
            await asyncio.sleep(delay/1000)
    async def cooldown(self,key,seconds):
        await self.redis.eval(COOLDOWN,1,'ndr:rate:{'+key+'}:cooldown',max(1,int(seconds*1000)))
    async def ping(self): return bool(await self.redis.ping())
    async def close(self): await self.redis.aclose()

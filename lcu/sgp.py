"""SGP 战绩数据源（队友战力用）

背景：LCU 原生 `/lol-match-history/v1/products/lol/{puuid}/matches` 有两个硬伤：
  1. **不支持按队列过滤** —— 想只看「本模式近 N 场」得自己从 100 场里筛；
  2. 单页 20 场、总量上限 100 场。
SGP（Service Gateway Proxy）是 Riot 自己的战绩服务，支持 `tag=q_450` 服务端
按队列过滤，且国服大区互通（同一 JWT 可跨区查）。

上游参考：sona 的 `src/lib/lcu.ts`（getSgpMatchHistory / getSgpServerId /
getEntitlementsToken）与 `src/types/sgp.ts`（SGP_SERVERS 端口表）。
本文件是 Python 改写：只取「取 token → 拼 URL → GET → 失败回退 LCU 原生」，
不做任何 UI / 聊天发送。AGPL-3.0 §5(a)：已修改。

失败降级链（三层，与上游一致）：
  SGP HTTP 失败  → 回退 LCU 原生接口并按 queueId 本地过滤
  服务器地址未知 → 同上
  token 取不到   → 同上

本模块所有方法**不抛异常**给调用方：拿不到就返回空列表 / None，让 UI 显示「--」。
"""

import json
import threading
import time
from typing import Any, Dict, List, Optional

from .connector import make_session

# ==================== token 过期策略 ====================
# 国服 accessToken 寿命实测为 600 秒（exp - iat）。
# 距过期不足这么多秒就主动换新 —— 留 90 秒余量，足够覆盖一次 5 人战绩查询
# （每人 1 次 SGP 请求，串行最坏约 8s×5=40s）而不至于中途失效。
EXPIRY_MARGIN_S = 90.0
# 取 token 失败后的重试间隔（对齐 LeagueAkari 的 setTimeout(..., 5000)）
TOKEN_RETRY_DELAY_S = 5.0
# 主动刷新拿到"同一个快过期 token"后的冷却秒数。
# 真机实测：token 只剩 54 秒时，LCU 的 /entitlements/v1/token 仍返回**同一个**
# 旧 token（尚未轮换）。没有这道冷却，每次查询都会白打一次 token 端点。
REFRESH_COOLDOWN_S = 30.0

# ==================== 国服 / 外服 SGP 地址表 ====================
# 数据来源：sona src/types/sgp.ts（上游注明整理自 LeagueAkari 的
# resources/builtin-config/sgp/league-servers.json）。国服各大区共享同一 JWT。
SGP_SERVERS: Dict[str, Optional[str]] = {
    # 国服
    'TENCENT_HN1': 'https://hn1-k8s-sgp.lol.qq.com:21019',
    'TENCENT_HN10': 'https://hn10-k8s-sgp.lol.qq.com:21019',
    'TENCENT_TJ100': 'https://tj100-sgp.lol.qq.com:21019',
    'TENCENT_TJ101': 'https://tj101-sgp.lol.qq.com:21019',
    'TENCENT_NJ100': 'https://nj100-sgp.lol.qq.com:21019',
    'TENCENT_GZ100': 'https://gz100-sgp.lol.qq.com:21019',
    'TENCENT_CQ100': 'https://cq100-sgp.lol.qq.com:21019',
    'TENCENT_BGP2': 'https://bgp2-k8s-sgp.lol.qq.com:21019',
    'TENCENT_PBE': 'https://pbe-sgp.lol.qq.com:21019',
    'TENCENT_PREPBE': 'https://prepbe-sgp.lol.qq.com:21019',
    # 外服（match-history 走 regional PP 集群）
    'TW2': 'https://apse1-red.pp.sgp.pvp.net',
    'SG2': 'https://apse1-red.pp.sgp.pvp.net',
    'PH2': 'https://apse1-red.pp.sgp.pvp.net',
    'VN2': 'https://apse1-red.pp.sgp.pvp.net',
    'TH2': 'https://apse1-red.pp.sgp.pvp.net',
    'JP1': 'https://apne1-red.pp.sgp.pvp.net',
    'KR': 'https://apne1-red.pp.sgp.pvp.net',
    'NA1': 'https://usw2-red.pp.sgp.pvp.net',
    'BR1': 'https://usw2-red.pp.sgp.pvp.net',
    'LA1': 'https://usw2-red.pp.sgp.pvp.net',
    'LA2': 'https://usw2-red.pp.sgp.pvp.net',
    'OC1': 'https://apse1-red.pp.sgp.pvp.net',
    'EUW': 'https://euc1-red.pp.sgp.pvp.net',
    'EUN1': 'https://euc1-red.pp.sgp.pvp.net',
    'TR1': 'https://euc1-red.pp.sgp.pvp.net',
    'RU': 'https://euc1-red.pp.sgp.pvp.net',
    'PBE': 'https://usw2-red.pp.sgp.pvp.net',
    'EUC1': 'https://euc1-red.pp.sgp.pvp.net',
    'USW2': 'https://usw2-red.pp.sgp.pvp.net',
    'APSE1': 'https://apse1-red.pp.sgp.pvp.net',
    'APNE1': 'https://apne1-red.pp.sgp.pvp.net',
}

# 国服 platformId 集合（需加 TENCENT_ 前缀才命中上面的 key）
TENCENT_PLATFORM_IDS = frozenset({
    'HN1', 'HN10', 'TJ100', 'TJ101', 'NJ100', 'GZ100', 'CQ100',
    'BGP2', 'PBE', 'PREPBE',
})

# platformId → SGP key 修正表（外服 issuer 子域与表 key 不一致的情况）
_PLATFORM_ALIASES = {
    'EUW1': 'EUW',
    'EUN1': 'EUN1',
    'NA1': 'NA1',
    'KR': 'KR',
    'JP1': 'JP1',
    'BR1': 'BR1',
    'LA1': 'LA1',
    'LA2': 'LA2',
    'OC1': 'OC1',
    'TR1': 'TR1',
    'RU': 'RU',
    'TW2': 'TW2',
    'SG2': 'SG2',
    'PH2': 'PH2',
    'VN2': 'VN2',
    'TH2': 'TH2',
}

# 英雄选择匿名模式的异或掩码（16 字节）
# 来源：sona src/lib/champ-select-puuid.ts。异或可逆，同一过程即可把
# obfuscatedPuuid 还原成真实 PUUID。
CHAMP_SELECT_PUUID_MASK = (
    129, 112, 118, 169, 244, 81, 80, 155,
    149, 152, 104, 19, 206, 145, 23, 231,
)

SGP_TIMEOUT = (3.0, 8.0)
SGP_UA = 'LeagueOfLegendsClient/14.13.596.7996 (rcp-be-lol-match-history)'


def deobfuscate_champ_select_puuid(obfuscated: Any) -> str:
    """把选人会话里的 obfuscatedPuuid 还原成可查询的真实 PUUID。

    格式不合法返回 ''（绝不把无效标识送进查询接口）。
    纯字符串运算，无 IO，可单测。
    """
    if not isinstance(obfuscated, str):
        return ''
    s = obfuscated.strip().lower().replace('-', '')
    if len(s) != 32:
        return ''
    try:
        raw = bytes.fromhex(s)
    except ValueError:
        return ''
    out = bytes(b ^ CHAMP_SELECT_PUUID_MASK[i] for i, b in enumerate(raw[:16]))
    h = out.hex()
    return '-'.join((h[0:8], h[8:12], h[12:16], h[16:20], h[20:32]))


def queue_id_to_tag(queue_id: Any) -> str:
    """queueId → SGP tag（如 450 → 'q_450'）。0/非法返回 ''（= 不过滤）。"""
    try:
        q = int(queue_id)
    except (TypeError, ValueError):
        return ''
    return 'q_%d' % q if q > 0 else ''


class SgpClient:
    """SGP 战绩查询 + 降级到 LCU 原生接口。

    线程安全：内部只持有不可变缓存（token 失效时间、服务器 key），
    实际 HTTP 由每次调用独立发起，可被线程池并发调用。
    """

    def __init__(self, api, ws=None):
        """api: LCUAPI 实例（复用它的 base_url / auth 走本地回环）。
        ws: WebSocketListener（可选）。

        token 管理采用**三层**策略，与 LeagueAkari 的 `_syncLcuEntitlements`
        （src/main/shards/league-client/lc-state/index.ts:310-367）同构：

          ① 首次按需拉取（_get_entitlements），失败 5s 后重试
             —— Akari: `loadEntitlementsToken` + `setTimeout(..., 5000)`
          ② 订阅 WS `/entitlements/v1/token`，推送到达即覆盖缓存
             —— Akari: `events.on('/entitlements/v1/token', e => setToken(e.data))`
          ③ 连接断开时清缓存
             —— Akari: `_onLcuNotConnected(() => setToken(null))`

        ⚠️ 关于②的一个**实测修正**（2026-12-02 国服 TJ101 实测）：
        上游 sona 的注释写「LCU 会在 token 即将过期时主动推送新 token，
        无需自己算过期时间」—— 这条在国服**不成立**。
        实测：13 分钟内只收到 1 次推送，且发生在 token **签发那一刻**
        （推送 23:27:38，token iat 23:27:37），之后 token 静默轮换、不再推送。
        所以②只能兜住"客户端主动告知变化"的情况（换号/重登/首次签发），
        **不能**替代过期检测。因此本类额外做 ④：解析 JWT 的 exp，
        提前 EXPIRY_MARGIN_S 秒主动刷新 —— 这是国服环境下唯一可靠的保活手段。
        """
        self._api = api
        self._ws = ws
        self._lock = threading.Lock()
        self._entitlements: Optional[Dict] = None
        self._expires_at: float = 0.0      # 缓存 token 的 exp（epoch 秒），0=未知
        # 主动刷新的"换了还是同一个"检测（真机踩到：LCU 在轮换前会返回同一个旧 token）
        self._last_refresh_sig: str = ''
        self._last_refresh_at: float = 0.0
        self._server_key: Optional[str] = None
        # v5.1.9: 会话级 queues 表缓存（客户端换区/重连时清空）。
        # 原 _queue_game_mode 每次调用都全量拉一次 /lol-game-queues/v1/queues,
        # 而选人面板每刷新一次都要调它, 属于会话内不变数据, 白白重复打 REST。
        self._queues_cache: Optional[List[Dict]] = None
        self._queues_lock = threading.Lock()
        self._http = make_session(verify=True)
        if ws is not None:
            self._subscribe_token_keepalive()

    # ---------- JWT 过期时间 ----------

    @staticmethod
    def parse_jwt_exp(token: Any) -> float:
        """从 JWT 里取出 exp（epoch 秒）。解析失败返回 0（= 当作"不知道"）。

        为什么需要它：国服 LCU 不会在 token 过期前推送新 token
        （见 __init__ 里 2026-12-02 的实测记录），所以必须自己判断何时该换。
        只读 payload 段，**不验签** —— 我们只需要一个时间戳，不信任其内容。
        """
        if not isinstance(token, str) or token.count('.') < 2:
            return 0.0
        try:
            import base64
            import json as _json
            payload = token.split('.')[1]
            payload += '=' * (-len(payload) % 4)
            data = _json.loads(base64.urlsafe_b64decode(payload))
            exp = data.get('exp')
            return float(exp) if isinstance(exp, (int, float)) and exp > 0 else 0.0
        except Exception:
            return 0.0

    def _store_entitlements(self, ent: Optional[Dict]):
        """写入 token 缓存（唯一写入点，同时更新 exp）。"""
        with self._lock:
            self._entitlements = ent
            self._expires_at = self.parse_jwt_exp(
                (ent or {}).get('accessToken')) if ent else 0.0

    def _refresh_if_expiring(self):
        """④ 主动提前刷新：缓存 token 距过期不足 EXPIRY_MARGIN_S 时先换掉。

        必须在每次查询前调用 —— 这是国服环境下真正起作用的保活手段
        （LCU 不推过期前的新 token，详见 __init__ 的实测说明）。

        ⚠️ **必须防"换了还是同一个"导致的每轮重取**（真机实测踩到）：
        LCU 在 token 快到期的窗口内（实测剩 54 秒时）REST 会**原样返回同一个**
        即将过期的 token —— 如果只看 exp 就重取，会变成"每轮查询都打一次
        /entitlements/v1/token，且拿回的仍是旧值"，5 人查询就白打 5 次。
        所以这里记住"上一次换到的 token 指纹"，若换回来还是同一个，
        就进入冷却期，不再重复尝试（把兜底交给 401 重试，那次 401 后
        LCU 通常已经签发新 token 了）。
        """
        now = time.time()
        with self._lock:
            ent = self._entitlements
            exp = self._expires_at
            last_sig = self._last_refresh_sig
            last_t = self._last_refresh_at
        if ent and exp and (exp - now) > EXPIRY_MARGIN_S:
            return                      # 还够用，不折腾
        if ent and not exp:
            return                      # 拿不到 exp（非标准 JWT）→ 只能靠 401 兜底

        # 刚试过、拿回来的还是同一份快过期 token → 冷却期内不再重试
        cur_sig = self._token_sig(ent)
        if cur_sig and cur_sig == last_sig and (now - last_t) < REFRESH_COOLDOWN_S:
            return

        fresh = self._get_entitlements(force=True)
        new_sig = self._token_sig(fresh)
        with self._lock:
            self._last_refresh_sig = new_sig
            self._last_refresh_at = now
        if new_sig and cur_sig and new_sig == cur_sig:
            print('[SGP] 刷新拿到同一个即将过期的 token（LCU 尚未签发新值），'
                  '进入 %ds 冷却，等 401 兜底' % int(REFRESH_COOLDOWN_S))

    @staticmethod
    def _token_sig(ent: Optional[Dict]) -> str:
        """token 指纹（只取末 12 位，避免把整个 JWT 存进内存做比较）。"""
        if not isinstance(ent, dict):
            return ''
        tok = ent.get('accessToken')
        if not isinstance(tok, str) or not tok:
            return ''
        return tok[-12:]

    def _subscribe_token_keepalive(self):
        """③ 订阅 LCU 的 token 推送（对应 Akari 的 events.on(...)）。

        推送到达即覆盖缓存；data 为 null 表示令牌作废，清缓存下次重拉。
        ⚠️ 别指望它保活 —— 国服只在签发时推一次（实测见 __init__）。
        """
        def _on_token(event):
            try:
                data = (event or {}).get('data')
                if isinstance(data, dict) and data.get('accessToken'):
                    self._store_entitlements(data)
                    print('[SGP] Entitlements Token 已通过 WS 事件更新')
                elif data is None:
                    self._store_entitlements(None)
                    print('[SGP] Entitlements Token 已清空（WS 事件）')
            except Exception as e:
                print(f'[SGP] token 推送处理异常: {type(e).__name__}: {e}')

        def _on_session_token(event):
            # 客户端换号/重登时会清空它 —— 这是"该换 entitlements token 了"的信号
            try:
                if (event or {}).get('data') is None:
                    self._store_entitlements(None)
            except Exception:
                pass

        try:
            self._ws.on('/entitlements/v1/token', _on_token)
            self._ws.on('/lol-league-session/v1/league-session-token', _on_session_token)
            self._subscribed = True
            print('[SGP] 已订阅 token 事件（仅兜住客户端推送，过期靠主动刷新）')
        except Exception as e:
            self._subscribed = False
            print(f'[SGP] 订阅 token 事件失败(退回 401 重取): '
                  f'{type(e).__name__}: {e}')

    @property
    def is_token_subscribed(self) -> bool:
        """WS 订阅是否成功。供启动后（日志接管之后）打一条确认日志用 ——
        SgpClient 构造发生在 log_capture.start() 之前，构造期的 print 进不了
        日志文件，所以订阅状态必须能被外部查询。"""
        return bool(getattr(self, '_subscribed', False))

    def on_disconnected(self):
        """③ 连接断开 → 清 token 缓存（对应 Akari 的 _onLcuNotConnected）。

        不清的话，重连到另一个账号/大区时会拿着旧 token 一直 401。
        """
        self._store_entitlements(None)
        with self._lock:
            self._server_key = None
        with self._queues_lock:
            self._queues_cache = None

    # ---------- token / 服务器 ----------

    def _get_entitlements(self, force: bool = False) -> Optional[Dict]:
        """① 取 Entitlements Token。失败返回 None（调用方降级）。

        force=False 时命中缓存直接返回；force=True 无条件重取。
        accessToken 是短命 JWT（实测 exp-iat = 600 秒），过期后 SGP 一律 401。
        """
        if not force:
            with self._lock:
                if self._entitlements:
                    return self._entitlements
        try:
            got = self._api.get('/entitlements/v1/token')
            if isinstance(got, dict) and got.get('accessToken'):
                self._store_entitlements(got)
                return got
        except Exception as e:
            print(f'[SGP] 取 Entitlements Token 失败: {type(e).__name__}: {e}')
        return None

    def _parse_server_from_issuer(self, issuer: str) -> str:
        """从 issuer URL 解析 SGP 服务器 key。

        国服格式：http://hn1-k8s-bcs-internal.lol.qq.com:28088
                  http://nj100-bcs-internal.lol.qq.com:28088（不含 k8s）
        外服格式：https://euw1-red.lol.sgp.pvp.net
        """
        import re
        if not issuer:
            return ''
        m = re.match(r'https?://([a-z0-9]+)(?:-[a-z0-9]+)*\.lol\.qq\.com', issuer, re.I)
        if m:
            code = m.group(1).upper()
            key = 'TENCENT_%s' % code
            return key if key in SGP_SERVERS else ''
        m = re.match(r'https?://([a-z0-9]+)-[a-z0-9]+\.(?:lol\.)?sgp\.pvp\.net', issuer, re.I)
        if m:
            code = m.group(1).upper()
            key = _PLATFORM_ALIASES.get(code, code)
            return key if key in SGP_SERVERS else ''
        return ''

    def get_server_key(self) -> str:
        """确定当前区服的 SGP key。优先 platformId（最接近官方 --region），
        失败再退回 issuer 解析。都没有返回 ''（调用方走 LCU 原生降级）。"""
        with self._lock:
            if self._server_key:
                return self._server_key
        key = ''
        # ① /lol-chat/v1/me 的 platformId
        try:
            me = self._api.get('/lol-chat/v1/me')
            platform = str((me or {}).get('platformId') or '').upper()
            if platform:
                cand = ('TENCENT_%s' % platform) if platform in TENCENT_PLATFORM_IDS \
                    else _PLATFORM_ALIASES.get(platform, platform)
                if cand in SGP_SERVERS:
                    key = cand
        except Exception:
            pass
        # ② issuer
        if not key:
            with self._lock:
                ent = self._entitlements
            if not ent:
                ent = self._get_entitlements()
            if ent:
                key = self._parse_server_from_issuer(str(ent.get('issuer') or ''))
        if key:
            with self._lock:
                self._server_key = key
        return key

    def reset(self):
        """客户端换区 / 重连后清缓存（token 与服务器都可能变）。"""
        with self._lock:
            self._entitlements = None
            self._server_key = None
        with self._queues_lock:
            self._queues_cache = None

    # ---------- 战绩查询 ----------

    def get_match_history(self, puuid: str, count: int = 20,
                          queue_id: Optional[int] = None,
                          start_index: int = 0) -> List[Dict]:
        """取某玩家近期战绩（SGP SUMMARY 结构，`games[].json.participants[]`）。

        优先 SGP（服务端按队列过滤）；任何一步失败都退回 LCU 原生接口并按
        queueId 本地过滤 —— 两条路径返回的都是**同一种** SGP 结构
        （原生那侧靠 _map_native_game_to_sgp 转换）。

        返回**永远**是 list（可能为空）。
        """
        if not puuid:
            return []
        # ④ 主动提前刷新：距过期不足 EXPIRY_MARGIN_S 就先换 token。
        # 这是国服环境下唯一可靠的保活手段（LCU 不在过期前推送，实测见 __init__）。
        # 放在这里而不是每次 HTTP 前，是因为一次 get_match_history 内部最多
        # 打 1 次请求；提前换好可以让整轮 5 人查询共用同一个有效 token。
        self._refresh_if_expiring()
        got = self._sgp_match_history(puuid, count, queue_id, start_index)
        # v5.3.2: SGP 返回空列表 ≠ 查询成功 —— 若指定了 queue 过滤而 SGP 只给
        # 空结果，必须降级到 LCU 原生（原生按 queueId 本地过滤会兜住"这个队列
        # 真没有"的场景，且可能因为 tag 映射差异找回 SGP 漏掉的对局）。
        if got is not None and (not queue_id or got):
            return got
        return self._native_match_history(puuid, count, queue_id, start_index)

    def _sgp_match_history(self, puuid: str, count: int,
                           queue_id: Optional[int],
                           start_index: int) -> Optional[List[Dict]]:
        """SGP 路径。失败返回 None（调用方据此降级）。

        即便有 ④ 的主动刷新，仍保留 **401 → 强制刷新 → 重试一次**：
        主动刷新依赖能够解析出的 exp，若客户端换了一种不透明的 token
        （parse_jwt_exp 返回 0）就只剩这条兜底。
        """
        tag = queue_id_to_tag(queue_id)
        for attempt in (0, 1):
            try:
                ent = self._get_entitlements(force=(attempt > 0))
                if not ent:
                    return None
                key = self.get_server_key()
                base = SGP_SERVERS.get(key) if key else None
                if not base:
                    return None
                url = ('%s/match-history-query/v1/products/lol/player/%s/SUMMARY'
                       '?startIndex=%d&count=%d'
                       % (base, puuid, int(start_index), int(count)))
                if tag:
                    url += '&tag=%s' % tag
                r = self._http.get(url, headers={
                    'Authorization': 'Bearer %s' % ent.get('accessToken'),
                    'User-Agent': SGP_UA,
                }, timeout=SGP_TIMEOUT)
                if r.status_code == 401 and attempt == 0:
                    # token 过期 → 强制刷新后重试一次（不必降级到原生，
                    # 原生接口不支持服务端队列过滤、且有 100 场上限）
                    print('[SGP] token 已过期(401), 刷新后重试')
                    self._store_entitlements(None)
                    continue
                if r.status_code != 200:
                    print(f'[SGP] 请求失败 {r.status_code}: {(r.text or "")[:200]}')
                    return None
                payload = r.json()
                games = payload.get('games') if isinstance(payload, dict) else None
                if not isinstance(games, list):
                    return None
                if not games and queue_id:
                    # 指定队列过滤却空结果：可能是 tag 映射不对/服务端过滤差异，
                    # 让调用方降级原生接口重试，而不是当成"真没打过"。
                    print(f'[SGP] queue_id={queue_id} 过滤后为空，降级原生接口')
                return games
            except Exception as e:
                print(f'[SGP] 战绩查询异常, 回退 LCU 原生: {type(e).__name__}: {e}')
                return None
        return None

    def _native_match_history(self, puuid: str, count: int,
                              queue_id: Optional[int],
                              start_index: int) -> List[Dict]:
        """LCU 原生降级路径：拉最近 100 场，按 queueId 本地过滤后分页。

        ⚠️ 返回前**必须**过 _map_native_game_to_sgp：LCU 原生是扁平结构
        （participants 直接挂在局对象上、每个 participant 的数值全塞在 stats 里），
        而上层评分函数读的是 SGP 的 `game['json']['participants']` 嵌套结构。
        原实现直接把原生局对象返回，导致 calculate_* 恒返回 None ——
        真机实测：SGP 一旦失败，所有人都会显示「萌新上线 无战绩」，
        而原生接口明明拿得到 21 局数据。
        """
        try:
            # 带队列过滤时必须从头拉（原生接口没有服务端过滤，只能本地筛）
            beg = 0 if queue_id else int(start_index)
            end = 99 if queue_id else int(start_index) + int(count) - 1
            raw = self._api.get_recent_matches(puuid, count=end - beg + 1)
            games = ((raw or {}).get('games') or {}).get('games') or []
            if not isinstance(games, list):
                return []
            if queue_id:
                try:
                    q = int(queue_id)
                    games = [g for g in games if int(g.get('queueId') or 0) == q]
                except (TypeError, ValueError):
                    pass
                games = games[int(start_index):int(start_index) + int(count)]
            return [self._map_native_game_to_sgp(g) for g in games if isinstance(g, dict)]
        except Exception as e:
            print(f'[SGP] LCU 原生战绩也失败: {type(e).__name__}: {e}')
            return []

    @staticmethod
    def _map_native_game_to_sgp(game: Dict) -> Dict:
        """把 LCU 原生对局压成 SGP SUMMARY 结构（上游 mapNativeMatchGameToSgpGame）。

        关键结构差异（真机实测 2026-12-02）：
          native: { gameId, gameMode, queueId, gameDuration,
                    participantIdentities: [{participantId, player:{puuid,...}}],
                    participants: [{ participantId, teamId, championId, stats:{...} }] }
          SGP:    { json: { gameId, gameMode, queueId, gameDuration,
                            participants: [{ puuid, teamId, championId,
                                             kills, deaths, ... 全平铺 }] } }

        ⚠️ **两个国服 LCU 的固有短板**（真机实锤，不是 bug，是数据源限制）：
          1. 列表端点 `/products/lol/{puuid}/matches` 对每局**只返回查询者本人那一条**
             participant（participants=1, participantIdentities=1）。
             要拿全 10 人必须逐局再打详情端点 `/lol-match-history/v1/games/{id}`
             —— 那等于 20 次额外请求，降级路径承担不起。
             **后果**：这条路径算不出海斗战力（1000-4000 那套需要同局 10 人做 z 分
             标准化，MIN_PARTICIPANTS=6 直接不满足），只能算综合评分（3.0-16.0 是
             单人纵向对比，不依赖队友）。调用方必须按"海斗分为 None"处理，
             不要把它当成"该玩家没有海斗战绩"。
          2. 原生没有 challenges 字段（SGP 很多指标来自它），也没有 timePlayed /
             turretTakedowns / detectorWardsPlaced / totalHealsOnTeammates /
             totalDamageShieldedOnTeammates —— 对应分项退化成"无贡献"，
             所以降级出来的综合分会比 SGP 略低。这是可接受的降级。
        """
        identities = {}
        for ident in (game.get('participantIdentities') or []):
            if isinstance(ident, dict):
                pid = ident.get('participantId')
                player = ident.get('player') or {}
                identities[pid] = player

        out_participants = []
        for p in (game.get('participants') or []):
            if not isinstance(p, dict):
                continue
            st = p.get('stats') or {}
            player = identities.get(p.get('participantId')) or {}
            out_participants.append({
                'puuid': str(player.get('puuid') or ''),
                'teamId': p.get('teamId'),
                'championId': p.get('championId'),
                # 原生把数值全塞在 stats 里，这里摊平到 participant 上
                'kills': st.get('kills'),
                'deaths': st.get('deaths'),
                'assists': st.get('assists'),
                'win': st.get('win'),
                'goldEarned': st.get('goldEarned'),
                'totalDamageDealtToChampions': st.get('totalDamageDealtToChampions'),
                'totalDamageTaken': st.get('totalDamageTaken'),
                'damageDealtToObjectives': st.get('damageDealtToObjectives'),
                'damageDealtToTurrets': st.get('damageDealtToTurrets'),
                'totalMinionsKilled': st.get('totalMinionsKilled'),
                'neutralMinionsKilled': st.get('neutralMinionsKilled'),
                'visionScore': st.get('visionScore'),
                'wardsPlaced': st.get('wardsPlaced'),
                'wardsKilled': st.get('wardsKilled'),
                'damageSelfMitigated': st.get('damageSelfMitigated'),
                'totalHeal': st.get('totalHeal'),
                'turretTakedowns': st.get('turretTakedowns'),
                # 下面这些原生没有，显式给 0（评分函数会当成"该项无贡献"）
                'timePlayed': st.get('timePlayed') or game.get('gameDuration'),
                'detectorWardsPlaced': st.get('detectorWardsPlaced') or 0,
                'totalHealsOnTeammates': st.get('totalHealsOnTeammates') or 0,
                'totalDamageShieldedOnTeammates':
                    st.get('totalDamageShieldedOnTeammates') or 0,
                'teamPosition': (p.get('timeline') or {}).get('lane') or '',
                'individualPosition': (p.get('timeline') or {}).get('lane') or '',
                'lane': (p.get('timeline') or {}).get('lane') or '',
                'challenges': {},
                'gameEndedInEarlySurrender':
                    bool(st.get('gameEndedInEarlySurrender')),
                'teamEarlySurrendered': bool(st.get('teamEarlySurrendered')),
            })

        return {
            'metadata': {
                'tags': ['q_%s' % game.get('queueId')],
                'participants': [p['puuid'] for p in out_participants],
                'match_id': '%s_%s' % (game.get('platformId'), game.get('gameId')),
            },
            'json': {
                'gameId': game.get('gameId'),
                'gameMode': game.get('gameMode'),
                'queueId': game.get('queueId'),
                'gameDuration': game.get('gameDuration'),
                'gameCreation': game.get('gameCreation'),
                'participants': out_participants,
            },
        }

    # ---------- 选人会话 ----------

    def get_champ_select_team(self) -> Dict[str, Any]:
        """从选人会话提取可分析的队友（含匿名模式 PUUID 还原 + 名字回填）。

        返回 {'queue_id': int, 'game_mode': str, 'my_cell': int, 'players': [...]}。
        不在选人阶段返回空结构（players 为空）。
        """
        out: Dict[str, Any] = {'queue_id': 0, 'game_mode': '', 'my_cell': -1, 'players': []}
        try:
            session = self._api.get_champ_select_session()
            if not isinstance(session, dict):
                return out
            # v5.3.8: 选人会话 id（session['id']）随每场对局变化，作为聊天发送的
            # 去重键一部分 —— 修复「阶段抖动导致同一选人会话重发两次」。
            out['session_id'] = str(session.get('id') or '')
            out['queue_id'] = int(session.get('queueId') or 0)
            out['my_cell'] = int(session.get('localPlayerCellId') or -1)
            out['game_mode'] = self._queue_game_mode(out['queue_id'])

            my_team = session.get('myTeam') or []
            players: List[Dict[str, Any]] = []
            for i, p in enumerate(my_team):
                if not isinstance(p, dict):
                    continue
                cell = int(p.get('cellId') or 0)
                # 斗魂等模式 myTeam 会有空位（championId=0 且无 puuid），跳过
                puuid = str(p.get('puuid') or '')
                if not puuid:
                    obf = p.get('obfuscatedPuuid')
                    if p.get('nameVisibilityType') == 'HIDDEN' and obf:
                        puuid = deobfuscate_champ_select_puuid(obf)
                if not puuid:
                    continue
                game_name = str(p.get('gameName') or '')
                tag_line = str(p.get('tagLine') or '')
                if not game_name:
                    # 匿名模式 ChampSelectSession 会清空 Riot ID，用真实 PUUID 回填
                    try:
                        sm = self._api.get('/lol-summoner/v1/summoners/puuid/%s' % puuid)
                        if isinstance(sm, dict):
                            game_name = str(sm.get('gameName')
                                            or sm.get('displayName') or '')
                            tag_line = str(sm.get('tagLine') or '')
                    except Exception:
                        pass
                players.append({
                    'cell_id': cell,
                    'floor': i + 1,
                    'puuid': puuid,
                    'game_name': game_name,
                    'tag_line': tag_line,
                    'champion_id': int(p.get('championId') or 0),
                    'is_me': cell == out['my_cell'],
                })
            out['players'] = players
        except Exception as e:
            print(f'[SGP] 读选人会话失败: {type(e).__name__}: {e}')
        return out

    def _queue_game_mode(self, queue_id: int) -> str:
        """queueId → gameMode（'KIWI' / 'ARAM' / 'CLASSIC' …）。查不到返回 ''。"""
        if queue_id <= 0:
            return ''
        try:
            with self._queues_lock:
                if self._queues_cache is None:
                    self._queues_cache = \
                        self._api.get('/lol-game-queues/v1/queues') or []
                queues = self._queues_cache
            for q in queues:
                if isinstance(q, dict) and int(q.get('id') or 0) == queue_id:
                    return str(q.get('gameMode') or '')
        except Exception:
            pass
        return ''


__all__ = [
    'SgpClient',
    'deobfuscate_champ_select_puuid',
    'queue_id_to_tag',
    'SGP_SERVERS',
]

"""队友战力评分 —— 参考 sona (https://github.com/WJZ-P/sona, AGPL-3.0) 公开算法改写

上游文件：
    src/lib/player-strength-score.ts   → 本文件 calculate_player_strength_score()
    src/lib/hex-mayhem-score.ts        → 本文件 calculate_hex_mayhem_score()
    src/lib/features.ts (评级/称号)     → 本文件 assign_team_titles()

改写说明（AGPL-3.0 §5(a) 显著标注已修改）：
    · 语言：TypeScript → Python；
    · 数据来源：上游跑在客户端内置 Chromium 里直接 fetch SGP，本文件只做**纯计算**，
      输入是 lcu/sgp.py 取回的 SGP SUMMARY JSON（dict），不碰网络、不碰 UI；
    · 展示方式：上游把结果拼成文本发到选人聊天框，本项目**默认不发聊天**，
      只把结构化结果交给独立浮层（ui/team_float.py，随客户端移动的置顶穿透窗）
      渲染；用户显式打开「自动发到聊天框」开关时才发一条合并文本。
    · 常量表（BASE_WEIGHTS / COMPOSITE_WEIGHTS / 评级阈值 / 称号表）与上游一致，
      这是刻意的 —— 数值口径要能对得上。

本模块无第三方依赖、无 IO，可脱离 Qt 与客户端单独单测。
"""

from typing import Any, Dict, List, Optional, Sequence, Tuple

# ==================== 综合评分（3.0 - 16.0，WeGame 风格） ====================

DISPLAY_MIN_SCORE = 3.0
DISPLAY_MAX_SCORE = 16.0
INTERNAL_MIN_SCORE = 0.0
INTERNAL_MAX_SCORE = 100.0
INTERNAL_NEUTRAL_SCORE = 50.0
# 放大中段表现差距，让差/好玩家更容易落在个位数/两位数两侧
DISPLAY_CONTRAST = 1.22

BASE_WEIGHTS = {
    'combat': 0.26,
    'win': 0.12,
    'damage': 0.18,
    'economy': 0.11,
    'objectives': 0.10,
    'vision': 0.08,
    'durability': 0.09,
    'farming': 0.06,
}

DEFAULT_OPTIONS = {
    # 最近战绩权重半衰期（SGP 按新到旧返回，越靠前权重越高）
    'recency_half_life': 18,
    # 低于该样本数仍计算，但会明显向中性分收缩
    'min_confidence_games': 3,
    # 达到该样本数视为满置信度
    'full_confidence_games': 16,
    # 样本足够时削弱极端局
    'trim_outliers': True,
    # 早投降局数据不完整，跳过
    'skip_early_surrender': True,
    # 有挂机队友的对局会污染表现数据，跳过
    'skip_afk_teammate': True,
}

# 评级阈值（与上游 getSonaStrengthGrade 一致）
GRADE_THRESHOLDS = (
    (15.0, 'legendary'),
    (13.5, 'carry'),
    (12.0, 'strong'),
    (10.8, 'reliable'),
    (9.5, 'balanced'),
    (8.0, 'unstable'),
    (6.3, 'risky'),
)

GRADE_LABELS_CN = {
    'legendary': '天籁主宰',
    'carry': '核心大腿',
    'strong': '稳定强点',
    'reliable': '可靠队友',
    'balanced': '均衡发挥',
    'unstable': '状态摇摆',
    'risky': '高风险点',
    'critical': '需要照顾',
}

# 队内称号（按分数名次发放，与上游 TEAM_POWER_TITLE_KEYS 顺序一致）
TEAM_TITLES = ('千里马', '上等马', '中等马', '下等马', '纯牛马')
TEAM_TITLE_EMOJI = ('🦄', '🏇', '🐎', '🐴', '🐂')
NEWBIE_TITLE = '萌新上线'
NEWBIE_EMOJI = '🆕'

ROLE_TARGETS = {
    'TOP': {'dpm': 650, 'gpm': 420, 'vision': 0.75, 'cs': 7.2},
    'JUNGLE': {'dpm': 560, 'gpm': 390, 'vision': 0.95, 'cs': 5.8},
    'MIDDLE': {'dpm': 730, 'gpm': 430, 'vision': 0.75, 'cs': 7.4},
    'BOTTOM': {'dpm': 760, 'gpm': 455, 'vision': 0.65, 'cs': 7.8},
    'UTILITY': {'dpm': 360, 'gpm': 285, 'vision': 1.65, 'cs': 1.3},
    'ARAM': {'dpm': 950, 'gpm': 470, 'vision': 0.28, 'cs': 4.2},
    'SPECIAL': {'dpm': 720, 'gpm': 430, 'vision': 0.25, 'cs': 4.5},
    'UNKNOWN': {'dpm': 620, 'gpm': 395, 'vision': 0.75, 'cs': 6.2},
}

# 大乱斗类 gameMode 集合 —— 这些模式没有分路、补刀与视野天然极低，
# 必须走 ARAM 基线而不是 UNKNOWN/标准模式基线。
#
# 真机实测(2026-12-02, queueId=2400)证实：海克斯大乱斗的 gameMode 是 'KIWI'，
# 上游 sona 的 inferStrengthRole 只判 'ARAM'，于是 KIWI 落到 UNKNOWN ——
# 用 cs 6.2 / 视野 0.75 的标准基线评价一场大乱斗，vision 直接 0.2 分、
# farming 14.9 分，白白拉低总分（这两项合计权重 0.14）。
ARAM_LIKE_MODES = frozenset({
    'ARAM',      # 嚎哭深渊经典大乱斗
    'KIWI',      # 海克斯大乱斗（真机实锤 gameMode 值）
    'BRAWL',     # 斗魂竞技场类（若有）
    'RANDOM',    # 兜底：客户端个别版本把它当独立 mode
})

# 大乱斗类模式是否把「视野」这一维剔除（权重按比例分给其它维）。
#
# 真机实测(2026-12-02)：一场 KIWI 里 vision 分恒为 0.2 —— 大乱斗全场没人买眼、
# 没有守卫可插，这一项对所有人都是 0，留着它只是给每个人白扣 8% 的权重。
# 注意是**重新分配**权重而不是归零：归零会让权重和变成 0.92，所有人的分数
# 被系统性压低约 8%。
ARAM_DROP_VISION_WEIGHT = True


# ==================== 基础工具（全部容错，绝不抛异常） ====================

def _num(v: Any) -> float:
    """把不确定类型的数值字段压成 float；非有限值一律 0。"""
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    try:
        f = float(v)
    except (TypeError, ValueError):
        return 0.0
    # NaN/Inf
    if f != f or f in (float('inf'), float('-inf')):
        return 0.0
    return f


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def _avg(values: Sequence[float]) -> float:
    if not values:
        return 0.0
    return sum(values) / len(values)


def _std(values: Sequence[float]) -> float:
    if not values:
        return 0.0
    m = _avg(values)
    return (_avg([(v - m) ** 2 for v in values])) ** 0.5


def _weighted_avg(values: Sequence[float], weights: Sequence[float]) -> float:
    total = sum(weights)
    if not values or total <= 0:
        return 0.0
    acc = 0.0
    for i, v in enumerate(values):
        w = weights[i] if i < len(weights) else 0.0
        acc += v * w
    return acc / total


def _percentile(sorted_values: Sequence[float], p: float) -> float:
    if not sorted_values:
        return 0.0
    idx = p * (len(sorted_values) - 1)
    lo = int(idx)
    hi = min(lo + 1, len(sorted_values) - 1)
    frac = idx - lo
    if lo == hi:
        return sorted_values[lo]
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * frac


def _score_range(value: float, zero_at: float, full_at: float) -> float:
    if full_at == zero_at:
        return 1.0 if value >= full_at else 0.0
    return _clamp((value - zero_at) / (full_at - zero_at), 0.0, 1.0)


def _safe_div(n: float, d: float) -> float:
    return n / d if d > 0 else 0.0


def _to_percent(v: float) -> float:
    return _clamp(v * 100.0, INTERNAL_MIN_SCORE, INTERNAL_MAX_SCORE)


def to_display_score(internal: float) -> float:
    """0-100 内部分 → 3.0-16.0 展示分（中段做 1.22 倍对比度拉伸）。"""
    n = _clamp(internal, INTERNAL_MIN_SCORE, INTERNAL_MAX_SCORE) / INTERNAL_MAX_SCORE
    contrasted = _clamp(0.5 + (n - 0.5) * DISPLAY_CONTRAST, 0.0, 1.0)
    return DISPLAY_MIN_SCORE + contrasted * (DISPLAY_MAX_SCORE - DISPLAY_MIN_SCORE)


DISPLAY_NEUTRAL_SCORE = to_display_score(INTERNAL_NEUTRAL_SCORE)


def _challenge_num(participant: Dict, key: str) -> float:
    ch = participant.get('challenges')
    if not isinstance(ch, dict):
        return 0.0
    return _num(ch.get(key))


def _challenge_flag(participant: Dict, key: str) -> bool:
    ch = participant.get('challenges')
    if not isinstance(ch, dict):
        return False
    v = ch.get(key)
    if v is True:
        return True
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return v > 0
    return False


# ==================== 综合评分：单局 ====================

def infer_role(game: Dict, participant: Dict) -> str:
    """推断分路。

    ⚠️ 大乱斗的所有变体（ARAM 450 / KIWI 海克斯大乱斗 2400 / 屠夫之桥 …）必须
    都归到 'ARAM'：它们的补刀与视野天然极低，用标准模式的基线（cs 6.2 / 视野
    0.75）去评会把人判成"发育/视野极差"。真机实测：KIWI 局被误判成 UNKNOWN 时
    vision 只拿到 0.2 分、farming 14.9 分，而这两项在权重里占 0.14。
    """
    js = game.get('json') or {}
    mode = str(js.get('gameMode') or '')
    # 所有"全随机、无分路"的乱斗类模式 → 用 ARAM 基线
    if mode in ARAM_LIKE_MODES:
        return 'ARAM'
    if mode in ('CHERRY', 'STRAWBERRY'):
        return 'SPECIAL'
    pos = str(participant.get('teamPosition')
              or participant.get('individualPosition')
              or participant.get('lane') or '').upper()
    if pos == 'TOP':
        return 'TOP'
    if pos == 'JUNGLE':
        return 'JUNGLE'
    if pos in ('MIDDLE', 'MID'):
        return 'MIDDLE'
    if pos in ('BOTTOM', 'BOT'):
        return 'BOTTOM'
    if pos in ('UTILITY', 'SUPPORT'):
        return 'UTILITY'
    return 'UNKNOWN'


def _calculate_combat(kda: float, kill_participation: float,
                      deaths: float, minutes: float) -> float:
    import math
    kda_score = _score_range(math.log1p(kda), math.log1p(1.1), math.log1p(6.2))
    part_score = _score_range(kill_participation, 0.32, 0.72)
    death_safety = 1.0 - _score_range(_safe_div(deaths, minutes), 0.18, 0.72)
    return _to_percent(kda_score * 0.38 + part_score * 0.42 + death_safety * 0.20)


def _calculate_win(game: Dict, participant: Dict) -> float:
    js = game.get('json') or {}
    mode = str(js.get('gameMode') or '')
    placement = int(_num(participant.get('placement')
                         or participant.get('subteamPlacement') or 0))
    if mode in ('CHERRY', 'STRAWBERRY') and placement > 0:
        if placement <= 1:
            return 100.0
        if placement <= 2:
            return 86.0
        if placement <= 4:
            return 64.0
        return 18.0
    return 100.0 if participant.get('win') else 18.0


def _calculate_damage(role: str, participant: Dict,
                      minutes: float, damage_share: float) -> float:
    excellent = 0.20 if role == 'UTILITY' else (0.26 if role == 'ARAM' else 0.29)
    share_score = _score_range(damage_share,
                               0.06 if role == 'UTILITY' else 0.10, excellent)
    dpm = _challenge_num(participant, 'damagePerMinute') or _safe_div(
        _num(participant.get('totalDamageDealtToChampions')), minutes)
    target = (ROLE_TARGETS.get(role) or ROLE_TARGETS['UNKNOWN'])['dpm']
    dpm_score = _score_range(dpm, target * 0.42, target)
    return _to_percent(share_score * 0.68 + dpm_score * 0.32)


def _calculate_economy(role: str, participant: Dict, minutes: float,
                       damage_share: float, gold_share: float) -> float:
    gpm = _challenge_num(participant, 'goldPerMinute') or _safe_div(
        _num(participant.get('goldEarned')), minutes)
    target = (ROLE_TARGETS.get(role) or ROLE_TARGETS['UNKNOWN'])['gpm']
    gpm_score = _score_range(gpm, target * 0.58, target)
    efficiency = damage_share / gold_share if gold_share > 0 else 0.0
    eff_score = _score_range(efficiency, 0.55,
                             1.05 if role == 'UTILITY' else 1.28)
    return _to_percent(eff_score * 0.56 + gpm_score * 0.44)


def _calculate_objectives(role: str, participant: Dict,
                          minutes: float, team_objective_damage: float) -> float:
    obj_damage = _num(participant.get('damageDealtToObjectives'))
    obj_share = _safe_div(obj_damage, team_objective_damage)
    obj_per_min = _safe_div(obj_damage, minutes)
    epic = _challenge_num(participant, 'dragonTakedowns') + \
        _challenge_num(participant, 'baronTakedowns')
    turret = _challenge_num(participant, 'turretTakedowns') or \
        _num(participant.get('turretTakedowns'))
    target = 360.0 if role == 'JUNGLE' else (290.0 if role == 'BOTTOM' else 230.0)

    damage_score = _score_range(obj_per_min, 20.0, target)
    share_score = _score_range(obj_share, 0.08,
                               0.45 if role == 'JUNGLE' else 0.32)
    takedown_score = _score_range(epic * 0.9 + turret * 0.45, 0.0, 2.2)
    return _to_percent(damage_score * 0.38 + share_score * 0.32 + takedown_score * 0.30)


def _calculate_vision(role: str, participant: Dict,
                      minutes: float, vision_per_minute: float) -> float:
    target = (ROLE_TARGETS.get(role) or ROLE_TARGETS['UNKNOWN'])['vision']
    vision_score = _score_range(vision_per_minute, target * 0.28, target)
    ward_work = _safe_div(
        _num(participant.get('wardsPlaced'))
        + _num(participant.get('wardsKilled'))
        + _num(participant.get('detectorWardsPlaced')) * 1.5
        + _challenge_num(participant, 'wardTakedowns') * 0.6
        + _challenge_num(participant, 'wardsGuarded') * 0.4,
        minutes)
    ward_score = _score_range(ward_work, 0.05,
                              0.75 if role == 'UTILITY' else 0.35)
    return _to_percent(vision_score * 0.72 + ward_score * 0.28)


def _calculate_durability(role: str, participant: Dict,
                          minutes: float, damage_taken_share: float) -> float:
    deaths_per_min = _safe_div(_num(participant.get('deaths')), minutes)
    survival = 1.0 - _score_range(deaths_per_min, 0.16, 0.70)
    pressure_target = 0.32 if role in ('TOP', 'UTILITY') else 0.24
    pressure = _score_range(damage_taken_share, 0.08, pressure_target)
    utility_per_min = _safe_div(
        _num(participant.get('damageSelfMitigated'))
        + _num(participant.get('totalHeal')) * 0.35
        + _num(participant.get('totalHealsOnTeammates')) * 0.8
        + _num(participant.get('totalDamageShieldedOnTeammates')),
        minutes)
    utility_target = 820.0 if role in ('UTILITY', 'TOP') else 560.0
    utility_score = _score_range(utility_per_min, utility_target * 0.18, utility_target)
    return _to_percent(survival * 0.46 + pressure * 0.32 + utility_score * 0.22)


def _calculate_farming(role: str, cs_per_minute: float) -> float:
    target = (ROLE_TARGETS.get(role) or ROLE_TARGETS['UNKNOWN'])['cs']
    return _to_percent(_score_range(cs_per_minute, target * 0.35, target))


# ==================== 综合评分：跳过判据 ====================

def has_afk_teammate(game: Dict, participant: Dict) -> bool:
    if _challenge_flag(participant, 'hadAfkTeammate'):
        return True
    js = game.get('json') or {}
    puuid = participant.get('puuid')
    team_id = participant.get('teamId')
    for item in (js.get('participants') or []):
        if not isinstance(item, dict):
            continue
        if item.get('teamId') == team_id and item.get('puuid') != puuid \
                and _challenge_flag(item, 'hadAfkTeammate'):
            return True
    return False


def should_skip_game(game: Dict, participant: Optional[Dict],
                     options: Optional[Dict] = None) -> bool:
    """早投降局 / 有挂机队友的对局一律跳过（数据失真）。"""
    if not participant:
        return True
    opts = dict(DEFAULT_OPTIONS)
    if options:
        opts.update(options)
    if opts['skip_early_surrender'] and (
            participant.get('gameEndedInEarlySurrender')
            or participant.get('teamEarlySurrendered')):
        return True
    if opts['skip_afk_teammate'] and has_afk_teammate(game, participant):
        return True
    return False


# ==================== 综合评分：单局发布 ====================

def calculate_game_strength_score(game: Dict, puuid: str,
                                  options: Optional[Dict] = None) -> Optional[Dict]:
    """算出指定玩家在**一局**里的 8 维分与 3.0-16.0 展示分；无法计算返回 None。"""
    opts = dict(DEFAULT_OPTIONS)
    if options:
        opts.update(options)

    js = game.get('json') or {}
    participants = js.get('participants') or []
    participant = None
    for item in participants:
        if isinstance(item, dict) and item.get('puuid') == puuid:
            participant = item
            break
    if participant is None:
        return None
    if should_skip_game(game, participant, opts):
        return None

    team = [p for p in participants
            if isinstance(p, dict) and p.get('teamId') == participant.get('teamId')]
    if not team:
        return None

    role = infer_role(game, participant)
    weights = dict(BASE_WEIGHTS)
    # 大乱斗类模式：视野一项没有区分度（全场没人买眼，人人 ≈0），留着它等于给
    # 所有人白扣一档分。把它的权重按比例分给其它维度，而不是简单归零
    # （归零会让权重和 < 1，整体分数被系统性地压低）。
    if role == 'ARAM' and ARAM_DROP_VISION_WEIGHT:
        dropped = weights.pop('vision', 0.0)
        remaining = sum(weights.values())
        if dropped > 0 and remaining > 0:
            for k in weights:
                weights[k] += dropped * (weights[k] / remaining)
    total_w = sum(weights.values())
    if total_w > 0:
        weights = {k: v / total_w for k, v in weights.items()}

    time_played = _num(participant.get('timePlayed')) or _num(js.get('gameDuration')) or 1.0
    minutes = max(time_played / 60.0, 1.0)

    team_kills = sum(_num(p.get('kills')) for p in team)
    team_damage = sum(_num(p.get('totalDamageDealtToChampions')) for p in team)
    team_gold = sum(_num(p.get('goldEarned')) for p in team)
    team_obj_damage = sum(_num(p.get('damageDealtToObjectives')) for p in team)
    team_damage_taken = sum(_num(p.get('totalDamageTaken')) for p in team)

    kills = _num(participant.get('kills'))
    deaths = _num(participant.get('deaths'))
    assists = _num(participant.get('assists'))
    takedowns = kills + assists
    kda = _challenge_num(participant, 'kda') or \
        _safe_div(takedowns, max(deaths, 1.0))
    kill_participation = _clamp(
        _challenge_num(participant, 'killParticipation') or
        _safe_div(takedowns, team_kills), 0.0, 1.0)
    damage_share = _clamp(
        _challenge_num(participant, 'teamDamagePercentage') or
        _safe_div(_num(participant.get('totalDamageDealtToChampions')), team_damage),
        0.0, 1.0)
    gold_share = _clamp(_safe_div(_num(participant.get('goldEarned')), team_gold), 0.0, 1.0)
    damage_taken_share = _clamp(
        _challenge_num(participant, 'damageTakenOnTeamPercentage') or
        _safe_div(_num(participant.get('totalDamageTaken')), team_damage_taken),
        0.0, 1.0)
    cs_per_min = _safe_div(
        _num(participant.get('totalMinionsKilled'))
        + _num(participant.get('neutralMinionsKilled')), minutes)
    vision_per_min = _challenge_num(participant, 'visionScorePerMinute') or \
        _safe_div(_num(participant.get('visionScore')), minutes)

    breakdown = {
        'combat': _calculate_combat(kda, kill_participation, deaths, minutes),
        'win': _calculate_win(game, participant),
        'damage': _calculate_damage(role, participant, minutes, damage_share),
        'economy': _calculate_economy(role, participant, minutes, damage_share, gold_share),
        'objectives': _calculate_objectives(role, participant, minutes, team_obj_damage),
        'vision': _calculate_vision(role, participant, minutes, vision_per_min),
        'durability': _calculate_durability(role, participant, minutes, damage_taken_share),
        'farming': _calculate_farming(role, cs_per_min),
    }
    internal = _clamp(sum(breakdown[k] * weights[k] for k in weights), 0.0, 100.0)

    return {
        'game_id': int(_num(js.get('gameId'))),
        'champion_id': int(_num(participant.get('championId'))),
        'role': role,
        'win': bool(participant.get('win')),
        'placement': int(_num(participant.get('placement')
                              or participant.get('subteamPlacement') or 0)),
        'score': to_display_score(internal),
        'breakdown': breakdown,
        'kda': kda,
        'kill_participation': kill_participation,
        'damage_share': damage_share,
    }


# ==================== 综合评分：多局汇总 ====================

def _get_grade(score: float) -> str:
    for threshold, grade in GRADE_THRESHOLDS:
        if score >= threshold:
            return grade
    return 'critical'


def calculate_player_strength_score(games: Sequence[Dict], puuid: str,
                                    options: Optional[Dict] = None) -> Optional[Dict]:
    """把一个玩家近期对局压成 {score, confidence, win_rate, kda, grade, ...}。

    games 需按**新到旧**排列（SGP 默认如此）。无任何有效对局时返回 None。
    """
    opts = dict(DEFAULT_OPTIONS)
    if options:
        opts.update(options)

    game_scores: List[Dict] = []
    for game in games:
        got = calculate_game_strength_score(game, puuid, opts)
        if got is not None:
            game_scores.append(got)
    if not game_scores:
        return None

    raw_scores = [g['score'] for g in game_scores]
    if opts['trim_outliers'] and len(raw_scores) >= 8:
        ordered = sorted(raw_scores)
        lo = _percentile(ordered, 0.05)
        hi = _percentile(ordered, 0.95)
        samples = [_clamp(v, lo, hi) for v in raw_scores]
    else:
        samples = list(raw_scores)

    half_life = max(int(opts['recency_half_life']), 1)
    weights = [0.5 ** (i / half_life) for i in range(len(samples))]

    raw = _weighted_avg(samples, weights)
    consistency = INTERNAL_NEUTRAL_SCORE
    if len(samples) > 1:
        consistency = _clamp(100.0 - _std(samples) * 14.0,
                             INTERNAL_MIN_SCORE, INTERNAL_MAX_SCORE)
    trend = INTERNAL_NEUTRAL_SCORE
    if len(samples) >= 8:
        recent = _avg(samples[:5])
        older = _avg(samples[5:])
        trend = _clamp(INTERNAL_NEUTRAL_SCORE + (recent - older) * 6.5,
                       INTERNAL_MIN_SCORE, INTERNAL_MAX_SCORE)

    conf_range = max(int(opts['full_confidence_games']) - int(opts['min_confidence_games']), 1)
    confidence = 0.35 + _clamp(
        (len(game_scores) - int(opts['min_confidence_games'])) / conf_range, 0.0, 1.0) * 0.65

    consistency_adj = _clamp((consistency - 50.0) * 0.012, -0.6, 0.6)
    trend_adj = _clamp((trend - 50.0) * 0.01, -0.5, 0.5)
    # 置信度抑制小样本噪声，但最低保留 72% 的真实差距
    conf_scale = 0.57 + confidence * 0.43
    score = _clamp(
        DISPLAY_NEUTRAL_SCORE + (raw - DISPLAY_NEUTRAL_SCORE) * conf_scale
        + consistency_adj + trend_adj,
        DISPLAY_MIN_SCORE, DISPLAY_MAX_SCORE)

    breakdown = {}
    for key in BASE_WEIGHTS:
        breakdown[key] = _weighted_avg([g['breakdown'][key] for g in game_scores], weights)

    return {
        'puuid': puuid,
        'score': score,
        'raw_score': raw,
        'confidence': confidence,
        'valid_games': len(game_scores),
        'win_rate': _weighted_avg([1.0 if g['win'] else 0.0 for g in game_scores], weights),
        'avg_kda': _weighted_avg([g['kda'] for g in game_scores], weights),
        'breakdown': breakdown,
        'grade': _get_grade(score),
        'games': game_scores,
    }


# ==================== 海斗战力（1000 - 4000，海克斯大乱斗专用） ====================

HEX_MAYHEM_GAME_MODE = 'KIWI'
HEX_MIN_SCORE = 1000.0
HEX_MAX_SCORE = 4000.0
HEX_AVERAGE_SCORE = 2500.0

HEX_DEFAULT_OPTIONS = {
    'recency_half_life': 12,
    'prior_games': 5,
    'min_game_duration_seconds': 300,
}

COMPOSITE_WEIGHTS = {
    'contribution': 0.42,
    'participation': 0.22,
    'survival': 0.20,
    'kda': 0.10,
    'push': 0.06,
}
# 贡献通道按强弱排序后的权重：最强的一条为主
CONTRIBUTION_CHANNEL_WEIGHTS = (0.6, 0.28, 0.12)
UTILITY_HEAL_SHIELD_WEIGHT = 0.7
HEAL_SHIELD_PARITY_RATIO = 0.4
# 比值 → 0-1 的对数 logistic 曲线陡峭度：比值 2 → 0.75，比值 0.5 → 0.25
RATIO_CURVE_EXPONENT = 1.6
# 单局 10 人综合表现标准差下限，避免全员表现接近时把微小差距放大
MIN_GAME_SPREAD = 0.04
MAX_GAME_Z = 2.5
# 胜负修正（z 分单位）
WIN_BONUS = 0.3
SCORE_Z_SCALE = 1.0
MIN_PARTICIPANTS = 6


def is_hex_mayhem_mode(game_mode: Any) -> bool:
    return str(game_mode or '').upper() == HEX_MAYHEM_GAME_MODE


def _ratio_score(value: float, reference: float) -> float:
    """把「本人 / 参照值」映射到 0-1：比值 1 → 0.5，对数对称，两端平滑饱和。

    参照值为 0（全队该项都是 0）时视为无信息，返回 0.5。
    """
    if not reference > 0:
        return 0.5
    if not value > 0:
        return 0.0
    powered = (value / reference) ** RATIO_CURVE_EXPONENT
    return powered / (1.0 + powered)


def _hex_tank_value(p: Dict) -> float:
    """承伤价值：(承受 + 自我减免) / sqrt(死亡数+1)。

    不折算死亡的话，频繁送死的人会因为「吃了很多伤害」被误判成优秀前排。
    """
    absorbed = _num(p.get('totalDamageTaken')) + _num(p.get('damageSelfMitigated'))
    return absorbed / ((_num(p.get('deaths')) + 1.0) ** 0.5)


def _hex_takedowns(p: Dict) -> float:
    return _num(p.get('kills')) + _num(p.get('assists'))


def _hex_kda(p: Dict) -> float:
    return _hex_takedowns(p) / max(_num(p.get('deaths')), 1.0)


def _hex_breakdown(p: Dict, team: Dict, whole: Dict) -> Dict[str, float]:
    damage = _ratio_score(_num(p.get('totalDamageDealtToChampions')), team['mean_damage'])
    tank = _ratio_score(_hex_tank_value(p), team['mean_tank'])

    heal_shield = _num(p.get('totalHealsOnTeammates')) + \
        _num(p.get('totalDamageShieldedOnTeammates'))
    heal_score = _ratio_score(heal_shield, team['mean_damage'] * HEAL_SHIELD_PARITY_RATIO)
    cc_score = _ratio_score(_num(p.get('timeCCingOthers')), whole['mean_cc'])
    utility = heal_score * UTILITY_HEAL_SHIELD_WEIGHT + \
        cc_score * (1.0 - UTILITY_HEAL_SHIELD_WEIGHT)

    channels = sorted([damage, tank, utility], reverse=True)
    contribution = sum(v * w for v, w in zip(channels, CONTRIBUTION_CHANNEL_WEIGHTS))

    return {
        'damage': damage,
        'tank': tank,
        'utility': utility,
        'contribution': contribution,
        'participation': _ratio_score(_hex_takedowns(p), team['mean_takedowns']),
        # 分子分母各 +1 平滑，避免 0 死亡时比值发散
        'survival': _ratio_score(team['mean_deaths'] + 1.0, _num(p.get('deaths')) + 1.0),
        'kda': _ratio_score(_hex_kda(p), whole['mean_kda']),
        'push': _ratio_score(_num(p.get('damageDealtToTurrets')), team['mean_turret_damage']),
    }


def _hex_composite(b: Dict[str, float]) -> float:
    return sum(b[k] * w for k, w in COMPOSITE_WEIGHTS.items())


def _hex_performance_to_score(perf: float) -> float:
    half = (HEX_MAX_SCORE - HEX_MIN_SCORE) / 2.0
    import math
    return _clamp(HEX_AVERAGE_SCORE + half * math.tanh(perf / SCORE_Z_SCALE),
                  HEX_MIN_SCORE, HEX_MAX_SCORE)


def calculate_hex_mayhem_game_score(game: Dict, puuid: str,
                                    options: Optional[Dict] = None) -> Optional[Dict]:
    """单局海斗分（1000-4000），仅反映这一局，未做样本收缩。"""
    opts = dict(HEX_DEFAULT_OPTIONS)
    if options:
        opts.update(options)

    js = game.get('json') or {}
    if not is_hex_mayhem_mode(js.get('gameMode')):
        return None
    participants = [p for p in (js.get('participants') or []) if isinstance(p, dict)]
    participant = next((p for p in participants if p.get('puuid') == puuid), None)
    if participant is None:
        return None
    if len(participants) < MIN_PARTICIPANTS:
        return None

    duration = _num(participant.get('timePlayed')) or _num(js.get('gameDuration'))
    if duration < float(opts['min_game_duration_seconds']):
        return None
    if should_skip_game(game, participant):
        return None

    whole = {
        'mean_kda': _avg([_hex_kda(p) for p in participants]),
        'mean_cc': _avg([_num(p.get('timeCCingOthers')) for p in participants]),
    }
    team_cache: Dict[Any, Dict[str, float]] = {}

    def team_ctx(team_id: Any) -> Dict[str, float]:
        if team_id not in team_cache:
            members = [p for p in participants if p.get('teamId') == team_id]
            team_cache[team_id] = {
                'mean_damage': _avg([_num(p.get('totalDamageDealtToChampions')) for p in members]),
                'mean_tank': _avg([_hex_tank_value(p) for p in members]),
                'mean_takedowns': _avg([_hex_takedowns(p) for p in members]),
                'mean_deaths': _avg([_num(p.get('deaths')) for p in members]),
                'mean_turret_damage': _avg([_num(p.get('damageDealtToTurrets')) for p in members]),
            }
        return team_cache[team_id]

    breakdowns = [_hex_breakdown(p, team_ctx(p.get('teamId')), whole) for p in participants]
    composites = [_hex_composite(b) for b in breakdowns]
    idx = participants.index(participant)

    spread = max(_std(composites), MIN_GAME_SPREAD)
    relative = _clamp((composites[idx] - _avg(composites)) / spread,
                      -MAX_GAME_Z, MAX_GAME_Z)
    performance = relative + (WIN_BONUS if participant.get('win') else -WIN_BONUS)

    return {
        'game_id': int(_num(js.get('gameId'))),
        'champion_id': int(_num(participant.get('championId'))),
        'win': bool(participant.get('win')),
        'score': _hex_performance_to_score(performance),
        'performance': performance,
        'breakdown': {k: v * 100.0 for k, v in breakdowns[idx].items()},
        # ⚠️ kda / kills / deaths / assists 必须一起带出来。
        # 上游 hex-mayhem-score.ts 的 HexMayhemGameScore 只有 score/performance，
        # 因为上游把"胜率/KDA"另走 matchStats 那一套算；本项目统一从 games[]
        # 取展示字段，缺了这三个会让海克斯大乱斗的 KDA 永远显示 '--'
        # （真机实测 2026-12-02：20 局 KIWI 里一个 kda 都提不出来）。
        'kda': _hex_kda(participant),
        'kills': int(_num(participant.get('kills'))),
        'deaths': int(_num(participant.get('deaths'))),
        'assists': int(_num(participant.get('assists'))),
    }


def calculate_hex_mayhem_score(games: Sequence[Dict], puuid: str,
                               options: Optional[Dict] = None) -> Optional[Dict]:
    """把玩家近期海克斯大乱斗对局压成 {score, confidence, win_rate, ...}。"""
    opts = dict(HEX_DEFAULT_OPTIONS)
    if options:
        opts.update(options)

    game_scores: List[Dict] = []
    for game in games:
        got = calculate_hex_mayhem_game_score(game, puuid, opts)
        if got is not None:
            game_scores.append(got)
    if not game_scores:
        return None

    half_life = max(int(opts['recency_half_life']), 1)
    weights = [0.5 ** (i / half_life) for i in range(len(game_scores))]

    avg_perf = _weighted_avg([g['performance'] for g in game_scores], weights)
    prior = max(int(opts['prior_games']), 0)
    confidence = len(game_scores) / (len(game_scores) + prior)

    breakdown = {}
    for key in COMPOSITE_WEIGHTS:
        breakdown[key] = _weighted_avg([g['breakdown'][key] for g in game_scores], weights)

    return {
        'puuid': puuid,
        'score': round(_hex_performance_to_score(avg_perf * confidence)),
        'raw_score': round(_hex_performance_to_score(avg_perf)),
        'confidence': confidence,
        'valid_games': len(game_scores),
        'win_rate': _weighted_avg([1.0 if g['win'] else 0.0 for g in game_scores], weights),
        'breakdown': breakdown,
        'games': game_scores,
    }


# ==================== 队内称号（按名次，不看绝对分） ====================

def format_title(index: int) -> Tuple[str, str]:
    """名次 → (emoji, 称号)。0 最好。超出 5 人给「萌新上线」。"""
    if 0 <= index < len(TEAM_TITLES):
        return TEAM_TITLE_EMOJI[index], TEAM_TITLES[index]
    return NEWBIE_EMOJI, NEWBIE_TITLE


def assign_team_titles(players: Sequence[Dict], use_hex: bool) -> Dict[int, Tuple[str, str]]:
    """给每个玩家分配队内称号。返回 {列表下标: (emoji, 称号)}。

    与上游 assignTeamPowerTitles 一致：**只按分数降序排名发称号**，
    不看胜率、不看绝对分 —— 5 人队永远是 5 个不同称号。
    查不到分数的玩家不在返回里（调用方按「萌新上线」兜底）。
    """
    scored: List[Tuple[int, float]] = []
    for i, p in enumerate(players):
        src = p.get('hex_mayhem_score') if use_hex else p.get('strength_score')
        if not src:
            continue
        value = src.get('score')
        if value is None:
            continue
        try:
            scored.append((i, float(value)))
        except (TypeError, ValueError):
            continue
    scored.sort(key=lambda x: x[1], reverse=True)
    return {idx: format_title(rank) for rank, (idx, _) in enumerate(scored)}


def fill_missing_titles(players: Sequence[Dict], use_hex: bool,
                        titles: Dict[int, Tuple[str, str]]):
    """给「有分数却没分到称号」的玩家补位，并回报补位明细。

    为什么需要它(v5.1.29 修)：
        2026-12-04 用户截图上 5 行全是「🆕 萌新上线」，但每行都带着真实的
        海斗战力(2435/1569/2405/2566/2961)。有分却没称号，界面在自相矛盾。
        调用点原来写的是 `titles.get(i, format_title(99))` —— 兜底恒为
        「萌新上线」，于是"为什么没进排名"被渲染成"这人没打过"，故障被静默。
        (与 v5.2.1 修过的「401 渲染成无战绩」是同一类错误。)

    参数:
        players / use_hex  与 assign_team_titles 同口径；
        titles             assign_team_titles 的返回值，**就地**补写。
    返回:
        (filled, unfilled)
          filled   = [(下标, 分数), ...] 已补上称号的
          unfilled = [(下标, 分数), ...] 称号表已用尽、补不上的（调用方应打日志）

    为什么是"按分数补位"而不是"跳过"：用户明确要求 5 人队显示 5 个不同称号。
    正常路径下 assign_team_titles 已经给出 5 个，本函数是防"判据漂移"的兜底，
    不应改变正常结果。
    """
    missing: List[Tuple[int, float]] = []
    for i, p in enumerate(players):
        if i in titles:
            continue
        src = p.get('hex_mayhem_score') if use_hex else p.get('strength_score')
        if not isinstance(src, dict):
            continue
        value = src.get('score')
        if value is None:
            continue          # 真没分数 —— 给「萌新上线」是对的
        try:
            missing.append((i, float(value)))
        except (TypeError, ValueError):
            continue
    if not missing:
        return ([], [])

    used = {t for _, t in titles.values()}
    free = [t for t in TEAM_TITLES if t not in used]
    missing.sort(key=lambda x: x[1], reverse=True)
    filled: List[Tuple[int, float]] = []
    unfilled: List[Tuple[int, float]] = []
    for rank, (idx, value) in enumerate(missing):
        if rank >= len(free):
            unfilled.append((idx, value))
            continue
        name = free[rank]
        titles[idx] = (TEAM_TITLE_EMOJI[TEAM_TITLES.index(name)], name)
        filled.append((idx, value))
    return (filled, unfilled)


__all__ = [
    'calculate_player_strength_score',
    'calculate_game_strength_score',
    'calculate_hex_mayhem_score',
    'calculate_hex_mayhem_game_score',
    'assign_team_titles',
    'fill_missing_titles',
    'format_title',
    'should_skip_game',
    'is_hex_mayhem_mode',
    'infer_role',
    'to_display_score',
    'GRADE_LABELS_CN',
    'TEAM_TITLES',
    'DISPLAY_MIN_SCORE',
    'DISPLAY_MAX_SCORE',
    'HEX_MIN_SCORE',
    'HEX_MAX_SCORE',
]

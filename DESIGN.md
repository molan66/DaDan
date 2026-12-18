# 大蛋桌面设计

1920×1080 键鼠桌面，主窗初始 1060×718，最小 860×590。夜间长时间驻留，深色采用海军蓝和青瓷色，浅色用霜白与墨蓝。采用专业仪表的精细刻度、清晰数字与一体式顶部导航。当前阶段有独立的流动折射晶体图案。真实内容先于装饰，列表与数据行保持平整。控制台分为当前操作、账号与近期战绩、用户自定义的快捷开关。小窗按阶段切换，战力条独立且穿透。玻璃只服务于层级与聚焦，文字在折射层上方。

首页快捷功能由用户选择，编辑器与首页均可滚动，添加或移除入口独立于功能开关。头像和名字整行是召唤师详情入口，不显示单独箭头。英雄优先级通过拖动排序，列表只保留移除按钮。战绩焦点边框仅在键盘导航时显示。

英雄页首次未连接且无缓存时只显示连接提示。获取图片前不显示搜索、分路和优先级面板。头像缓存可用后显示英雄库，标题行提示更新进度。更新失败时可手动重试，完全没有图片时也可以在连接后按名称查看。图片与文字列表独立更新，以免获取头像时反复重置滚动位置。所有英雄图片组件使用 bridge.heroIcons，按英雄编号查找带内容摘要的本机文件地址。

## UI contract

QML files all in ui/ (no subfolder). PySide6 6.12.1. `import QtQuick`, `import QtQuick.Layouts`, `import QtQuick.Controls.Basic`. Root of each page Item sized by parent with 28px outer margins already applied (usable w=804..1004, h=452..585), set title inside each page. Use native Qt Quick controls with meaningful accessible names, keyboard operation, all labels Simplified Chinese. Use `T` singleton for colors, `bridge` is context property QObject, always exists. NO JS assignment to backend. All page commands via `bridge.send("key", value)` (always two args). Numeric page indices 0 home 1 heroes 2 history 3 settings 4 logs. Per page handlers may be local. Maintain scroll independently.

### Shared components provided by lead

- T singleton properties `dark` bool, `glass` bool, `motion` bool, `bg`, `panel`, `surface`, `hover`, `line`, `text`, `sub`, `muted`, `accent`, `accentInk`, `positive`, `danger`, `warning`, `blue` colors, `font` family string. Default type sizes in logical pixels are 13 for hints, 14 for body, 16 for sections and 22 for pages. The compact and original options use the T singleton throughout. `T.tint(color,alpha)` function.
- `Glass {}` Rectangle-like Item with radius:18, optional strong:bool, draws clipped material, default.children normal. `Txt { text: ... }` Text with T.text and T.body, elide right, vertically centered. `Btn { text: ...; tone: "normal"; onClicked: ... }` Basic.Button height 38, tone normal/primary/danger/quiet. `Toggle { checked: ...; onClicked: ... }` Basic.Switch. `Portrait { cid: int; url: string; size: int; radius: int }` Hero image w/h=size, auto cid lookup, optional url overrides. `Glyph { name: string; size: 18; color: T.sub }` icon, names home,heroes,history,settings,logs,close,minus,plus,search,back,next,up,down,refresh,trash,check,grip,play,stop,window,copy,shield,info,arrow,clock,eye,warning,chevron,more,moon,sun,filter.

### Data from lead

- bridge.settings QVariantMap, uses old v5 keys. send('set', {key: key, value: value}) ; bridge.heroes QVariantList of {id:int,name,title,roles:list[str],search,icon:url}; bridge.hero(id:int) returns same shape. bridge.settings.preferred_champions list[int]; send('prefer',listOfInts) persists full new order. bridge.matches list of recent match summaries {id:string,win:bool,champion:int,mode:string,time:string,duration:string,k:int,d:int,a:int,gold:int,cs:int,damage:int,position:string}; send('refresh',0), send('detail',id), send('detail','') close. bridge.detail map {} if none otherwise {id:string,loading:bool,error:string,players:list} with each player {team:int 100/200,me:bool,win:bool,name:string,champion:int,level,k,d,a,gold,cs,damage,taken:int,items:list,spells:list,augments:list}; each equipment/spell/augment {id:int,name:string,icon:url,rarity:string}. bridge.page int, send('page',index).
- bridge.licenseInfo {ok:bool,trial:bool,machine,status,days:int,expiry}; send('activate',code), send('copy',string), send('scan',0), bridge.cacheInfo normalized list {key:string,name:string,bytes:int,count:int}, send('clean',listOfKeys). bridge.logs list of {time,level,text} strings level info/warn/error. send('clearLogs',0). bridge.busy bool for account and history refresh. bridge.settings has keys auto_queue,auto_accept,auto_play_again,auto_start_on_connect (each with _delay suffix number),auto_select_champion,auto_pick_champion,auto_preinput_champion,auto_honor,team_power_panel,team_power_post_chat,team_power_fetch_count,lol_launch_to_overlay,lol_launch_to_overlay_delay,theme ('dark','light','system'),glass,reduced_motion. All commands deliver toast feedback automatically on errors.

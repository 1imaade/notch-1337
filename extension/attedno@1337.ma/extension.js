import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import St from 'gi://St';
import Cairo from 'gi://cairo';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';

const BUS_NAME = 'org.attedno.Service';
const OBJ_PATH = '/org/attedno/Service';
const IFACE_NAME = 'org.attedno.Service';

const IFACE_XML = `
<node>
  <interface name="${IFACE_NAME}">
    <method name="GetState">
      <arg type="s" name="state_json" direction="out"/>
    </method>
    <method name="SyncNow"/>
    <method name="OpenLogin">
      <arg type="s" name="target" direction="in"/>
    </method>
    <method name="ToggleOffToday"/>
    <method name="ToggleOffDate">
      <arg type="s" name="date_iso" direction="in"/>
    </method>
    <method name="SetPanelPosition">
      <arg type="s" name="position" direction="in"/>
    </method>
    <method name="OpenPreferences"/>
    <method name="TestIdleAlert"/>
    <method name="TestIdleSound"/>
    <method name="StopIdleAlert"/>
    <method name="RegisterExtension">
      <arg type="b" name="active" direction="in"/>
    </method>
    <method name="RegisterIdleFlash">
      <arg type="b" name="ready" direction="in"/>
    </method>
    <signal name="StateChanged">
      <arg type="s" name="state_json"/>
    </signal>
    <signal name="ToggleNotchRequested"/>
    <signal name="IdleAlertTriggered">
      <arg type="s" name="color_hex"/>
      <arg type="d" name="opacity"/>
      <arg type="d" name="duration_sec"/>
    </signal>
    <signal name="IdleAlertStopped"/>
  </interface>
</node>`;

const AttendoProxy = Gio.DBusProxy.makeProxyWrapper(IFACE_XML);

const CORAL = [1.0, 107 / 255, 53 / 255];
const AMBER = [245 / 255, 176 / 255, 65 / 255];
const MAGENTA = [224 / 255, 92 / 255, 224 / 255];
const MINT = [52 / 255, 211 / 255, 153 / 255];

function statusRgb(status) {
    if (status === 'locked')
        return AMBER;
    if (status === 'done')
        return MINT;
    return CORAL;
}

function roundedRect(cr, x, y, w, h, r) {
    const rad = Math.min(r, w / 2, h / 2);
    cr.newSubPath();
    cr.arc(x + w - rad, y + rad, rad, -Math.PI / 2, 0);
    cr.arc(x + w - rad, y + h - rad, rad, 0, Math.PI / 2);
    cr.arc(x + rad, y + h - rad, rad, Math.PI / 2, Math.PI);
    cr.arc(x + rad, y + rad, rad, Math.PI, 1.5 * Math.PI);
    cr.closePath();
}

const AttendoPanelTrigger = GObject.registerClass(
class AttendoPanelTrigger extends PanelMenu.Button {
    _init(onHoverEnter, onHoverLeave, onToggleClick) {
        super._init(0.5, 'notch | 1337');
        this._state = null;
        this._onHoverEnter = onHoverEnter;
        this._onHoverLeave = onHoverLeave;
        this._onToggleClick = onToggleClick;

        this._barBox = new St.BoxLayout({
            style_class: 'attedno-panel-box',
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._ring = new St.DrawingArea({width: 14, height: 14, y_align: Clutter.ActorAlign.CENTER});
        this._ring.connect('repaint', area => this._drawRing(area));

        this._clock = new St.Label({
            text: '--:--',
            style_class: 'attedno-panel-clock',
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._eta = new St.Label({
            text: '',
            style_class: 'attedno-panel-eta',
            y_align: Clutter.ActorAlign.CENTER,
            visible: false,
        });

        this._barBox.add_child(this._ring);
        this._barBox.add_child(this._clock);
        this._barBox.add_child(this._eta);
        this.add_child(this._barBox);

        this.connect('enter-event', () => {
            this._onHoverEnter();
            return Clutter.EVENT_PROPAGATE;
        });
        this.connect('leave-event', () => {
            this._onHoverLeave();
            return Clutter.EVENT_PROPAGATE;
        });
    }

    vfunc_event(event) {
        const t = event.type();
        if (t === Clutter.EventType.BUTTON_PRESS || t === Clutter.EventType.TOUCH_BEGIN) {
            this._onToggleClick();
            return Clutter.EVENT_STOP;
        }
        return super.vfunc_event(event);
    }

    _drawRing(area) {
        const [w, h] = area.get_surface_size();
        const cr = area.get_context();
        const cx = w / 2;
        const cy = h / 2;
        const r = Math.min(w, h) / 2 - 1.8;
        const p = Math.max(0, Math.min(1, this._state?.daily_progress ?? 0));
        const [crR, crG, crB] = statusRgb(this._state?.status ?? 'active');

        cr.setLineCap(Cairo.LineCap.ROUND);
        cr.setLineWidth(2.0);
        cr.setSourceRGBA(1, 1, 1, 0.22);
        cr.arc(cx, cy, r, 0, 2 * Math.PI);
        cr.stroke();
        if (p > 0.01) {
            cr.setSourceRGBA(crR, crG, crB, 0.96);
            cr.arc(cx, cy, r, -Math.PI / 2, -Math.PI / 2 + 2 * Math.PI * p);
            cr.stroke();
        }
        cr.$dispose();
    }

    applyState(st) {
        this._state = st;
        this._clock.set_text(st.today_short || '00:00');
        this._clock.remove_style_class_name('attedno-panel-locked');
        this._clock.remove_style_class_name('attedno-panel-done');
        if (st.status === 'locked')
            this._clock.add_style_class_name('attedno-panel-locked');
        else if (st.status === 'done')
            this._clock.add_style_class_name('attedno-panel-done');

        if (st.show_eta_in_bar && st.eta_clock && st.status === 'active') {
            this._eta.set_text(`· → ${st.eta_clock}`);
            this._eta.visible = true;
        } else {
            this._eta.visible = false;
        }
        this._ring.queue_repaint();
    }
});

export default class AttendoExtension extends Extension {
    enable() {
        this._state = null;
        this._mode = 'closed'; // 'closed' | 'expanded'
        this._activeTab = 'now';
        this._panelPos = 'right';
        this._edgePollTimer = 0;
        this._bgAnimTimer = 0;
        this._meterAnimTimer = 0;
        this._introTimer = 0;
        this._introPlayed = false;
        this._introActive = false;
        this._introProgress = 1.0;
        this._introStart = 0;
        this._profileBgAlpha = 0.0;
        this._bgAnimFrom = 0.0;
        this._bgAnimTo = 0.0;
        this._bgAnimStart = 0;
        this._tabSeen = new Set();
        this._mDaily = 0.0;
        this._mPeriod = 0.0;
        this._mStatsIn = 0.0;
        this._mFromD = 0.0;
        this._mFromP = 0.0;
        this._mFromS = 0.0;
        this._mToD = 0.0;
        this._mToP = 0.0;
        this._mToS = 0.0;
        this._mAnimStart = 0;
        this._mAnimDur = 260;
        this._flashActors = [];
        this._flashTimer = 0;
        this._idleSigId = 0;
        this._idleStopSigId = 0;

        this._buildNotchChrome();
        this._spawnTrigger(this._panelPos);
        this._startEdgeWatcher();

        this._proxy = new AttendoProxy(
            Gio.DBus.session,
            BUS_NAME,
            OBJ_PATH,
            (proxy, error) => {
                if (error)
                    return;
                this._signalId = proxy.connectSignal('StateChanged', (_p, _s, [jsonStr]) => {
                    this._onStateJson(jsonStr);
                });
                this._toggleSigId = proxy.connectSignal('ToggleNotchRequested', () => {
                    this._onTriggerClick();
                });
                this._idleSigId = proxy.connectSignal('IdleAlertTriggered', (_p, _s, [colorHex, opacity, durationSec]) => {
                    this._triggerScreenFlash(colorHex, opacity, durationSec);
                });
                this._idleStopSigId = proxy.connectSignal('IdleAlertStopped', () => {
                    this._clearScreenFlash();
                });
                this._ownerId = proxy.connect('notify::g-name-owner', () => {
                    if (proxy.g_name_owner)
                        this._syncInitial();
                });
                if (proxy.g_name_owner)
                    this._syncInitial();
            }
        );
    }

    _spawnTrigger(pos) {
        if (this._trigger) {
            this._trigger.destroy();
            this._trigger = null;
        }
        this._panelPos = pos === 'right' ? 'right' : 'center';
        const idx = this._panelPos === 'center' ? 1 : 0;
        this._trigger = new AttendoPanelTrigger(
            () => this._onTriggerEnter(),
            () => this._onTriggerLeave(),
            () => this._onTriggerClick()
        );
        Main.panel.addToStatusArea('attedno-indicator', this._trigger, idx, this._panelPos);
        if (this._state)
            this._trigger.applyState(this._state);
    }

    _buildNotchChrome() {
        this._notch = new St.Widget({
            layout_manager: new Clutter.BinLayout(),
            reactive: true,
            visible: false,
        });
        this._notchBgArea = new St.DrawingArea({x_expand: true, y_expand: true});
        this._notchBgArea.connect('repaint', area => this._drawNotchMesh(area));
        this._notch.add_child(this._notchBgArea);
        this._notch.connect('notify::allocation', () => this._notchBgArea?.queue_repaint());

        // Single Direct 5-Tab Notch Sheet
        this._expandedBox = new St.BoxLayout({
            vertical: true,
            style_class: 'attedno-notch-expanded',
            visible: true,
        });

        this._shellBodyStack = new St.Widget({
            layout_manager: new Clutter.BinLayout(),
            x_expand: true,
        });
        this._dashboardBox = new St.BoxLayout({
            vertical: true,
            x_expand: true,
            style: 'spacing: 10px;',
        });
        this._introArea = new St.DrawingArea({
            x_expand: true,
            y_expand: true,
            reactive: true,
            visible: false,
        });
        this._introArea.connect('repaint', area => this._drawIntro(area));
        this._introArea.connect('button-press-event', () => {
            this._finishIntro(true);
            return Clutter.EVENT_STOP;
        });

        const hdrWrap = new St.Widget({
            layout_manager: new Clutter.BinLayout(),
            x_expand: true,
            reactive: true,
        });
        hdrWrap.connect('scroll-event', (_w, ev) => {
            const dir = ev.get_scroll_direction();
            if (dir === Clutter.ScrollDirection.UP || dir === Clutter.ScrollDirection.LEFT) {
                this._stepTab(-1);
                return Clutter.EVENT_STOP;
            }
            if (dir === Clutter.ScrollDirection.DOWN || dir === Clutter.ScrollDirection.RIGHT) {
                this._stepTab(1);
                return Clutter.EVENT_STOP;
            }
            if (dir === Clutter.ScrollDirection.SMOOTH) {
                const [dx, dy] = ev.get_scroll_delta();
                const d = Math.abs(dx) >= Math.abs(dy) ? dx : dy;
                if (d < -0.35) {
                    this._stepTab(-1);
                    return Clutter.EVENT_STOP;
                }
                if (d > 0.35) {
                    this._stepTab(1);
                    return Clutter.EVENT_STOP;
                }
            }
            return Clutter.EVENT_PROPAGATE;
        });

        const hdrBgLayer = new St.Widget({x_expand: true, y_expand: true});
        this._tabHighlight = new St.Widget({
            style_class: 'attedno-tab-indicator',
            width: 50,
            height: 26,
        });
        hdrBgLayer.add_child(this._tabHighlight);

        const hdr = new St.BoxLayout({style: 'spacing: 3px;', x_expand: true, y_align: Clutter.ActorAlign.CENTER});
        this._tNow = new St.Button({label: 'Today', style_class: 'attedno-tab-btn active'});
        this._tWeek = new St.Button({label: 'Week', style_class: 'attedno-tab-btn'});
        this._tStats = new St.Button({label: 'Stats', style_class: 'attedno-tab-btn'});
        this._tSess = new St.Button({label: 'Sessions', style_class: 'attedno-tab-btn'});
        this._tProf = new St.Button({label: 'Profile', style_class: 'attedno-tab-btn'});
        this._tNow.connect('clicked', () => this._switchTab('now'));
        this._tWeek.connect('clicked', () => this._switchTab('week'));
        this._tStats.connect('clicked', () => this._switchTab('stats'));
        this._tSess.connect('clicked', () => this._switchTab('sessions'));
        this._tProf.connect('clicked', () => this._switchTab('profile'));
        hdr.add_child(this._tNow);
        hdr.add_child(this._tWeek);
        hdr.add_child(this._tStats);
        hdr.add_child(this._tSess);
        hdr.add_child(this._tProf);
        hdr.add_child(new St.Widget({x_expand: true}));

        this._eChip = new St.Button({label: 'Period · 0%', style_class: 'attedno-status-chip', y_align: Clutter.ActorAlign.CENTER});
        this._eChip.connect('clicked', () => {
            if (this._state?.simulate_mode)
                this._call('SetSimulateMode', new GLib.Variant('(b)', [false]));
            else
                this._switchTab('stats');
        });
        const ePrefs = new St.Button({
            style_class: 'attedno-dot-btn',
            child: new St.Icon({icon_name: 'emblem-system-symbolic', icon_size: 13}),
        });
        ePrefs.connect('clicked', () => {
            this._closeNotch();
            this._call('OpenPreferences');
        });
        hdr.add_child(this._eChip);
        hdr.add_child(ePrefs);
        hdrWrap.add_child(hdrBgLayer);
        hdrWrap.add_child(hdr);
        hdr.connect('notify::allocation', () => {
            if (!this._tabHighlightInitialized && this._notch?.visible) {
                this._tabHighlightInitialized = true;
                this._positionTabIndicator(this._activeTab, false);
            }
        });
        this._dashboardBox.add_child(hdrWrap);

        this._tabButtons = {
            now: this._tNow,
            week: this._tWeek,
            stats: this._tStats,
            sessions: this._tSess,
            profile: this._tProf,
        };

        this._tabStack = new St.Widget({
            layout_manager: new Clutter.BinLayout(),
            clip_to_allocation: true,
            x_expand: true,
        });

        // Single-column Tab Stack: Today Card | Week | Stats | Sessions
        this._rTodayCard = new St.BoxLayout({
            vertical: true,
            style_class: 'attedno-left-card',
            x_expand: true,
            style: 'spacing: 12px;',
        });
        const heroRow = new St.BoxLayout({style: 'spacing: 14px;', y_align: Clutter.ActorAlign.CENTER});
        this._eRing = new St.DrawingArea({width: 56, height: 56, y_align: Clutter.ActorAlign.CENTER});
        this._eRing.connect('repaint', area => this._drawBadgeRing(area, 4.0, 12.5));
        const heroInfo = new St.BoxLayout({vertical: true, style: 'spacing: 1px;', y_align: Clutter.ActorAlign.CENTER, x_expand: true});
        this._eKicker = new St.Label({text: 'iait-lac · On Track ●', style_class: 'attedno-sub'});
        this._eClock = new St.Label({text: '00:00:00', style_class: 'attedno-hero-clock'});
        heroInfo.add_child(this._eKicker);
        heroInfo.add_child(this._eClock);

        this._eCredit = new St.Label({
            text: '0h · +1h',
            style_class: 'attedno-credit-pill',
            y_align: Clutter.ActorAlign.START,
        });
        heroRow.add_child(this._eRing);
        heroRow.add_child(heroInfo);
        heroRow.add_child(this._eCredit);

        this._todayCapsule = new St.DrawingArea({height: 34});
        this._todayCapsule.connect('repaint', area => this._drawTodayCapsuleBar(area));

        const leftBtns = new St.BoxLayout({style: 'spacing: 10px;', style_class: 'attedno-pill-row'});
        const lSync = new St.Button({label: '↻ Sync', style_class: 'attedno-dark-pill', x_expand: true});
        lSync.connect('clicked', () => this._call('SyncNow'));
        this._lOff = new St.Button({label: 'Off Day', style_class: 'attedno-dark-pill', x_expand: true});
        this._lOff.connect('clicked', () => this._call('ToggleOffToday'));
        leftBtns.add_child(lSync);
        leftBtns.add_child(this._lOff);

        this._rTodayCard.add_child(heroRow);
        this._rTodayCard.add_child(this._todayCapsule);
        this._rTodayCard.add_child(leftBtns);

        this._rNow = new St.BoxLayout({
            vertical: true,
            style_class: 'attedno-tab-card',
            x_expand: true,
            style: 'spacing: 7px;',
            visible: false,
        });
        const rnHead = new St.BoxLayout();
        rnHead.add_child(new St.Label({text: 'Today Pace', style_class: 'attedno-sub', x_expand: true}));
        this._rnMeta = new St.Label({text: '3h credited', style_class: 'attedno-sub'});
        rnHead.add_child(this._rnMeta);
        this._rNow.add_child(rnHead);

        this._tickRuler = new St.DrawingArea({height: 30});
        this._tickRuler.connect('repaint', area => this._drawTickRuler(area));
        this._rNow.add_child(this._tickRuler);

        this._capsuleBar = new St.DrawingArea({height: 30});
        this._capsuleBar.connect('repaint', area => this._drawCapsuleBar(area));
        this._rNow.add_child(this._capsuleBar);

        const wkHdr = new St.BoxLayout();
        wkHdr.add_child(new St.Label({text: 'This Week', style_class: 'attedno-sub', x_expand: true}));
        wkHdr.add_child(new St.Label({text: 'Click day = Off', style_class: 'attedno-sub', style: 'opacity: 0.65;'}));
        this._rNow.add_child(wkHdr);

        this._hoverWeekIdx = -1;
        this._weekStrip = new St.DrawingArea({height: 54, reactive: true});
        this._weekStrip.connect('repaint', area => this._drawWeekStrip(area));
        this._weekStrip.connect('motion-event', (_a, ev) => {
            const days = this._state?.days ?? [];
            if (days.length === 0)
                return Clutter.EVENT_PROPAGATE;
            const [ok, lx] = this._weekStrip.transform_stage_point(...ev.get_coords());
            if (!ok)
                return Clutter.EVENT_PROPAGATE;
            const w = this._weekStrip.width;
            const tileW = (w - 5 * (days.length - 1)) / days.length;
            const rawIdx = Math.floor(lx / (tileW + 5));
            const idx = rawIdx >= 0 && rawIdx < days.length ? rawIdx : -1;
            if (idx !== this._hoverWeekIdx) {
                this._hoverWeekIdx = idx;
                this._weekStrip.queue_repaint();
            }
            return Clutter.EVENT_PROPAGATE;
        });
        this._weekStrip.connect('leave-event', () => {
            if (this._hoverWeekIdx !== -1) {
                this._hoverWeekIdx = -1;
                this._weekStrip.queue_repaint();
            }
            return Clutter.EVENT_PROPAGATE;
        });
        this._weekStrip.connect('button-press-event', (_a, ev) => {
            const days = this._state?.days ?? [];
            if (days.length === 0)
                return Clutter.EVENT_PROPAGATE;
            const [ok, lx] = this._weekStrip.transform_stage_point(...ev.get_coords());
            if (!ok)
                return Clutter.EVENT_PROPAGATE;
            const w = this._weekStrip.width;
            const tileW = (w - 5 * (days.length - 1)) / days.length;
            const idx = Math.floor(lx / (tileW + 5));
            if (idx >= 0 && idx < days.length) {
                this._call('ToggleOffDate', new GLib.Variant('(s)', [days[idx].date_iso]));
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
        this._rNow.add_child(this._weekStrip);

        const rnBot = new St.BoxLayout({style: 'spacing: 6px;'});
        this._intraBtn = new St.Button({label: '42 Intra · Link', style_class: 'attedno-status-chip'});
        this._intraBtn.connect('clicked', () => {
            this._closeNotch();
            this._call('OpenLogin', new GLib.Variant('(s)', ['intra']));
        });
        this._attBtn = new St.Button({label: 'Attendo · Link', style_class: 'attedno-status-chip'});
        this._attBtn.connect('clicked', () => {
            this._closeNotch();
            this._call('OpenLogin', new GLib.Variant('(s)', ['attendo']));
        });
        this._posBtn = new St.Button({label: 'Near Clock', style_class: 'attedno-tab-btn'});
        this._posBtn.connect('clicked', () => {
            const next = this._panelPos === 'center' ? 'right' : 'center';
            this._call('SetPanelPosition', new GLib.Variant('(s)', [next]));
            this._spawnTrigger(next);
        });
        rnBot.add_child(this._intraBtn);
        rnBot.add_child(this._attBtn);
        rnBot.add_child(new St.Widget({x_expand: true}));
        rnBot.add_child(this._posBtn);
        this._rNow.add_child(rnBot);

        this._rStats = new St.BoxLayout({
            vertical: true,
            style_class: 'attedno-tab-card',
            x_expand: true,
            style: 'spacing: 6px;',
            visible: false,
        });
        this._stPeriod = new St.Label({text: 'Attendo Period', style_class: 'attedno-sub'});
        this._rStats.add_child(this._stPeriod);
        this._dualGauge = new St.DrawingArea({height: 92});
        this._dualGauge.connect('repaint', area => this._drawDualGauge(area));
        this._rStats.add_child(this._dualGauge);
        const legRow = new St.BoxLayout({
            style: 'spacing: 8px;',
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        });
        legRow.add_child(new St.Widget({
            style: 'width: 7px; height: 7px; border-radius: 999px; background-color: #F5B041;',
            y_align: Clutter.ActorAlign.CENTER,
        }));
        this._stLegPeriod = new St.Label({text: 'Period 0%', style_class: 'attedno-sub'});
        legRow.add_child(this._stLegPeriod);
        legRow.add_child(new St.Label({text: '·', style_class: 'attedno-sub'}));
        legRow.add_child(new St.Widget({
            style: 'width: 7px; height: 7px; border-radius: 999px; background-color: #E05CE0;',
            y_align: Clutter.ActorAlign.CENTER,
        }));
        this._stLegToday = new St.Label({text: 'Today 0%', style_class: 'attedno-sub'});
        legRow.add_child(this._stLegToday);
        this._rStats.add_child(legRow);
        const stRow = new St.BoxLayout({style: 'spacing: 8px;'});
        this._stNet = this._makeStatCard('Period Net', '0h');
        this._stCred = this._makeStatCard('Daily Pace', '0h/d');
        this._stRem = this._makeStatCard('Remaining', '30h');
        stRow.add_child(this._stNet.box);
        stRow.add_child(this._stCred.box);
        stRow.add_child(this._stRem.box);
        this._rStats.add_child(stRow);

        this._rSess = new St.BoxLayout({
            vertical: true,
            style_class: 'attedno-tab-card',
            x_expand: true,
            style: 'spacing: 6px;',
            visible: false,
        });
        const rsHdr = new St.BoxLayout();
        rsHdr.add_child(new St.Label({text: 'Recent Sessions', style_class: 'attedno-sub', x_expand: true}));
        this._rsSum = new St.Label({text: 'Week 0h', style_class: 'attedno-sub'});
        rsHdr.add_child(this._rsSum);
        this._rSess.add_child(rsHdr);
        this._rsList = new St.BoxLayout({vertical: true, style: 'spacing: 5px;'});
        this._rSess.add_child(this._rsList);
        this._rSess.add_child(new St.Label({
            text: 'Locks pause automatically · Only active time counts',
            style_class: 'attedno-sub',
            style: 'opacity: 0.62;',
        }));

        this._rProf = new St.BoxLayout({
            vertical: true,
            style_class: 'attedno-profile-mesh',
            x_expand: true,
            style: 'spacing: 12px;',
            visible: false,
        });

        this._prAvatarBin = new St.Bin({
            style_class: 'attedno-avatar',
            x_align: Clutter.ActorAlign.START,
        });
        this._prAvatarInit = new St.Label({
            text: '42',
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._prAvatarBin.set_child(this._prAvatarInit);
        this._rProf.add_child(this._prAvatarBin);

        const prNameRow = new St.BoxLayout({style: 'spacing: 10px;', y_align: Clutter.ActorAlign.CENTER});
        const prMeta = new St.BoxLayout({vertical: true, style: 'spacing: 2px;', x_expand: true});
        this._prName = new St.Label({text: 'Student', style_class: 'attedno-profile-name'});
        this._prHandle = new St.Label({text: '@login', style_class: 'attedno-profile-sub'});
        prMeta.add_child(this._prName);
        prMeta.add_child(this._prHandle);

        const prActs = new St.BoxLayout({style: 'spacing: 8px;', y_align: Clutter.ActorAlign.CENTER});
        this._prLinkBtn = new St.Button({
            label: 'Connect',
            style_class: 'attedno-outline-pill',
            y_align: Clutter.ActorAlign.CENTER,
        });
        this._prLinkBtn.connect('clicked', () => {
            if (this._state?.intra_linked || this._state?.simulate_mode) {
                this._call('SyncNow');
            } else {
                this._closeNotch();
                this._call('OpenLogin', new GLib.Variant('(s)', ['intra']));
            }
        });
        const bmIcon = new St.DrawingArea({width: 15, height: 15});
        bmIcon.connect('repaint', area => {
            const [w, h] = area.get_surface_size();
            const cr = area.get_context();
            const s = Math.min(w, h);
            const cx = w / 2;
            const cy = h / 2;
            const bw = s * 0.54;
            const bh = s * 0.68;
            const x0 = cx - bw / 2;
            const y0 = cy - bh / 2 + 0.5;
            cr.setSourceRGBA(1, 1, 1, 0.96);
            cr.setLineCap(Cairo.LineCap.ROUND);
            cr.setLineJoin(Cairo.LineJoin.ROUND);
            cr.setLineWidth(1.6);
            cr.moveTo(x0, y0);
            cr.lineTo(x0 + bw, y0);
            cr.lineTo(x0 + bw, y0 + bh);
            cr.lineTo(cx, y0 + bh * 0.72);
            cr.lineTo(x0, y0 + bh);
            cr.closePath();
            cr.stroke();
            cr.$dispose();
        });
        const prBookmark = new St.Button({
            style_class: 'attedno-outline-circle',
            y_align: Clutter.ActorAlign.CENTER,
            child: bmIcon,
        });
        prBookmark.connect('clicked', () => {
            this._closeNotch();
            this._call('OpenLogin', new GLib.Variant('(s)', ['intra']));
        });
        prActs.add_child(this._prLinkBtn);
        prActs.add_child(prBookmark);

        prNameRow.add_child(prMeta);
        prNameRow.add_child(prActs);
        this._rProf.add_child(prNameRow);

        const prStats = new St.BoxLayout({style: 'spacing: 8px; padding: 2px 0;'});
        this._prLvl = this._makeProfileStatCol('starred-symbolic', '—', 'Level');
        this._prCohort = this._makeProfileStatCol('x-office-document-symbolic', '—', 'Cohort · Promo');
        this._prCampus = this._makeProfileStatCol('avatar-default-symbolic', '1337', 'Campus');
        prStats.add_child(this._prLvl.box);
        prStats.add_child(this._prCohort.box);
        prStats.add_child(this._prCampus.box);
        this._rProf.add_child(prStats);

        const prCtaBtn = new St.Button({style_class: 'attedno-white-cta', x_expand: true});
        const prCtaBox = new St.BoxLayout({x_expand: true, y_align: Clutter.ActorAlign.CENTER});
        const prCtaCircle = new St.Bin({
            style_class: 'attedno-black-circle',
            y_align: Clutter.ActorAlign.CENTER,
            child: new St.Icon({icon_name: 'go-next-symbolic', icon_size: 15}),
        });
        this._prCtaLbl = new St.Label({
            text: 'Open 42 Intra',
            style_class: 'attedno-white-cta-label',
            x_expand: true,
            x_align: Clutter.ActorAlign.CENTER,
        });
        prCtaBox.add_child(prCtaCircle);
        prCtaBox.add_child(this._prCtaLbl);
        prCtaBox.add_child(new St.Widget({width: 34}));
        prCtaBtn.set_child(prCtaBox);
        prCtaBtn.connect('clicked', () => {
            if (this._state?.intra_linked || this._state?.simulate_mode) {
                const login = this._state?.profile?.login || this._state?.username || 'me';
                try {
                    Gio.AppInfo.launch_default_for_uri(`https://profile.intra.42.fr/users/${login}`, null);
                } catch (_e) {}
                this._closeNotch();
            } else {
                this._closeNotch();
                this._call('OpenLogin', new GLib.Variant('(s)', ['intra']));
            }
        });
        this._rProf.add_child(prCtaBtn);

        this._tabViews = {
            now: this._rTodayCard,
            week: this._rNow,
            stats: this._rStats,
            sessions: this._rSess,
            profile: this._rProf,
        };
        for (const v of Object.values(this._tabViews)) {
            v.y_align = Clutter.ActorAlign.START;
            this._tabStack.add_child(v);
        }
        this._dashboardBox.add_child(this._tabStack);
        this._shellBodyStack.add_child(this._dashboardBox);
        this._shellBodyStack.add_child(this._introArea);
        this._expandedBox.add_child(this._shellBodyStack);

        this._notch.add_child(this._expandedBox);
        Main.layoutManager.addChrome(this._notch, {
            affectsStruts: false,
            trackFullscreen: true,
        });
    }

    _animationsEnabled() {
        try {
            return St.Settings.get().enable_animations;
        } catch (_e) {
            return true;
        }
    }

    _positionTabIndicator(tab, animate = true) {
        const btn = this._tabButtons?.[tab];
        if (!btn || !this._tabHighlight)
            return;
        const [bx, by] = btn.get_position();
        const [bw, bh] = btn.get_size();
        if (bw <= 0 || bh <= 0)
            return;
        this._tabHighlight.remove_all_transitions();
        if (!animate || !this._animationsEnabled()) {
            this._tabHighlight.set_position(bx, by);
            this._tabHighlight.set_size(bw, bh);
            return;
        }
        this._tabHighlight.ease({
            x: bx,
            y: by,
            width: bw,
            height: bh,
            duration: 180,
            mode: Clutter.AnimationMode.EASE_OUT_CUBIC,
        });
    }

    _animateProfileBg(targetAlpha, instant = false) {
        if (instant || !this._animationsEnabled()) {
            if (this._bgAnimTimer) {
                GLib.source_remove(this._bgAnimTimer);
                this._bgAnimTimer = 0;
            }
            this._profileBgAlpha = targetAlpha;
            this._notchBgArea?.queue_repaint();
            return;
        }
        if (Math.abs(this._profileBgAlpha - targetAlpha) < 0.005) {
            this._profileBgAlpha = targetAlpha;
            return;
        }
        this._bgAnimFrom = this._profileBgAlpha;
        this._bgAnimTo = targetAlpha;
        this._bgAnimStart = GLib.get_monotonic_time();
        if (!this._bgAnimTimer) {
            this._bgAnimTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 16, () => {
                const elapsedMs = (GLib.get_monotonic_time() - this._bgAnimStart) / 1000;
                const t = Math.min(1, Math.max(0, elapsedMs / 200));
                const eased = 1 - Math.pow(1 - t, 3);
                this._profileBgAlpha = this._bgAnimFrom + (this._bgAnimTo - this._bgAnimFrom) * eased;
                this._notchBgArea?.queue_repaint();
                if (t >= 1) {
                    this._profileBgAlpha = this._bgAnimTo;
                    this._bgAnimTimer = 0;
                    return GLib.SOURCE_REMOVE;
                }
                return GLib.SOURCE_CONTINUE;
            });
        }
    }

    _stepTab(delta) {
        const order = ['now', 'week', 'stats', 'sessions', 'profile'];
        const cur = order.indexOf(this._activeTab);
        const idx = cur >= 0 ? cur : 0;
        const nxt = Math.max(0, Math.min(order.length - 1, idx + delta));
        if (nxt !== idx)
            this._switchTab(order[nxt]);
    }

    _animateMeters(dailyTarget, periodTarget, fromZero = false, durationMs = 260) {
        const dT = Math.max(0, Math.min(1, dailyTarget ?? 0));
        const pT = Math.max(0, Math.min(1, periodTarget ?? 0));
        if (!this._animationsEnabled() || !this._notch?.visible) {
            if (this._meterAnimTimer) {
                GLib.source_remove(this._meterAnimTimer);
                this._meterAnimTimer = 0;
            }
            this._mDaily = dT;
            this._mPeriod = pT;
            this._mStatsIn = dT;
            this._mToD = dT;
            this._mToP = pT;
            this._mToS = dT;
            this._repaintActiveMeters();
            return;
        }
        if (fromZero) {
            this._mDaily = 0;
            this._mPeriod = 0;
            this._mStatsIn = 0;
        }
        if (!fromZero && Math.abs(dT - this._mDaily) <= 0.002 && Math.abs(pT - this._mPeriod) <= 0.002) {
            this._mToD = dT;
            this._mToP = pT;
            this._mToS = dT;
            return;
        }
        this._mFromD = this._mDaily;
        this._mFromP = this._mPeriod;
        this._mFromS = this._mStatsIn;
        this._mToD = dT;
        this._mToP = pT;
        this._mToS = dT;
        this._mAnimStart = GLib.get_monotonic_time();
        this._mAnimDur = Math.max(120, durationMs);
        this._repaintActiveMeters();
        if (!this._meterAnimTimer) {
            this._meterAnimTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 16, () => {
                const elapsedMs = (GLib.get_monotonic_time() - this._mAnimStart) / 1000;
                const t = Math.min(1, Math.max(0, elapsedMs / this._mAnimDur));
                const eased = 1 - Math.pow(1 - t, 3);
                this._mDaily = this._mFromD + (this._mToD - this._mFromD) * eased;
                this._mPeriod = this._mFromP + (this._mToP - this._mFromP) * eased;
                this._mStatsIn = this._mFromS + (this._mToS - this._mFromS) * eased;
                this._repaintActiveMeters();
                if (t >= 1) {
                    this._mDaily = this._mToD;
                    this._mPeriod = this._mToP;
                    this._mStatsIn = this._mToS;
                    this._meterAnimTimer = 0;
                    return GLib.SOURCE_REMOVE;
                }
                return GLib.SOURCE_CONTINUE;
            });
        }
    }

    _repaintActiveMeters() {
        if (this._activeTab === 'now') {
            this._eRing?.queue_repaint();
            this._todayCapsule?.queue_repaint();
        } else if (this._activeTab === 'week') {
            this._tickRuler?.queue_repaint();
            this._capsuleBar?.queue_repaint();
        } else if (this._activeTab === 'stats') {
            this._dualGauge?.queue_repaint();
        }
    }

    _replayFirstVisit(tab) {
        if (!this._animationsEnabled() || !this._notch?.visible)
            return;
        const dT = Math.max(0, Math.min(1, this._state?.daily_progress ?? 0));
        const pT = Math.max(0, Math.min(1, (this._state?.period_pct ?? 0) / 100));
        this._animateMeters(dT, pT, true, 280);

        const staggerChildren = (actors, gapsMs) => {
            for (let i = 0; i < actors.length; i++) {
                const a = actors[i];
                if (!a)
                    continue;
                a.remove_all_transitions();
                a.opacity = 0;
                a.translation_y = 7;
                a.ease({
                    opacity: 255,
                    translation_y: 0,
                    duration: 190,
                    delay: gapsMs[i] ?? 0,
                    mode: Clutter.AnimationMode.EASE_OUT_CUBIC,
                });
            }
        };

        if (tab === 'stats') {
            staggerChildren([this._stNet?.box, this._stCred?.box, this._stRem?.box], [0, 26, 48]);
        } else if (tab === 'sessions') {
            staggerChildren(this._rsList.get_children().slice(0, 4), [0, 24, 44, 60]);
        } else if (tab === 'profile') {
            staggerChildren(this._rProf.get_children().slice(1, 4), [0, 26, 48]);
        }
    }

    _makeProfileStatCol(iconName, val, subtitle) {
        const col = new St.BoxLayout({vertical: true, style: 'spacing: 3px;', x_expand: true});
        const top = new St.BoxLayout({style: 'spacing: 5px;', y_align: Clutter.ActorAlign.CENTER});
        top.add_child(new St.Icon({icon_name: iconName, icon_size: 14, style: 'color: #FFFFFF;'}));
        const v = new St.Label({text: val, style_class: 'attedno-profile-stat'});
        top.add_child(v);
        col.add_child(top);
        col.add_child(new St.Label({text: subtitle, style_class: 'attedno-profile-sub'}));
        return {box: col, val: v};
    }

    _makeStatCard(title, val) {
        const box = new St.BoxLayout({vertical: true, style_class: 'attedno-stat-card', x_expand: true});
        const t = new St.Label({text: title, style_class: 'attedno-sub'});
        const v = new St.Label({text: val, style_class: 'attedno-headline'});
        box.add_child(t);
        box.add_child(v);
        return {box, val: v};
    }

    _switchTab(tab, instant = false) {
        const order = ['now', 'week', 'stats', 'sessions', 'profile'];
        const prevTab = this._activeTab;
        const oldIdx = order.indexOf(prevTab);
        const newIdx = order.indexOf(tab);
        const dir = newIdx >= oldIdx ? 1 : -1;
        this._activeTab = tab;

        const anim = !instant && this._animationsEnabled() && this._notch?.visible && prevTab !== tab;
        const firstVisit = !instant && this._notch?.visible && !this._tabSeen.has(tab);
        if (firstVisit)
            this._tabSeen.add(tab);
        const inView = this._tabViews[tab];
        const outView = prevTab !== tab ? this._tabViews[prevTab] : null;

        for (const [k, view] of Object.entries(this._tabViews)) {
            view.remove_all_transitions();
            if (k !== tab && k !== prevTab) {
                view.visible = false;
                view.opacity = 255;
                view.translation_x = 0;
            }
        }

        if (inView) {
            const [, natH] = inView.get_preferred_height(420);
            const targetH = Math.max(120, Math.round(natH));
            this._tabStack.remove_all_transitions();
            if (anim) {
                this._tabStack.ease({
                    height: targetH,
                    duration: 180,
                    mode: Clutter.AnimationMode.EASE_OUT_CUBIC,
                });
            } else {
                this._tabStack.height = targetH;
            }

            if (anim) {
                if (!inView.visible) {
                    inView.opacity = 0;
                    inView.translation_x = dir * 18;
                    inView.visible = true;
                }
                inView.ease({
                    opacity: 255,
                    translation_x: 0,
                    duration: 180,
                    mode: Clutter.AnimationMode.EASE_OUT_CUBIC,
                });
            } else {
                inView.visible = true;
                inView.opacity = 255;
                inView.translation_x = 0;
            }
        }

        if (outView) {
            if (anim) {
                outView.ease({
                    opacity: 0,
                    translation_x: -dir * 12,
                    duration: 130,
                    mode: Clutter.AnimationMode.EASE_OUT_CUBIC,
                    onComplete: () => {
                        if (this._activeTab !== prevTab) {
                            outView.visible = false;
                            outView.opacity = 255;
                            outView.translation_x = 0;
                        }
                    },
                });
            } else {
                outView.visible = false;
                outView.opacity = 255;
                outView.translation_x = 0;
            }
        }

        this._expandedBox.remove_style_class_name('profile-bg');
        if (tab === 'profile') {
            this._expandedBox.add_style_class_name('profile-bg');
            this._animateProfileBg(1.0, instant);
        } else {
            this._animateProfileBg(0.0, instant);
        }

        this._tNow.remove_style_class_name('active');
        this._tWeek.remove_style_class_name('active');
        this._tStats.remove_style_class_name('active');
        this._tSess.remove_style_class_name('active');
        this._tProf.remove_style_class_name('active');
        this._tabButtons[tab]?.add_style_class_name('active');
        this._positionTabIndicator(tab, anim);
        this._syncPeriodChip();
        if (firstVisit)
            this._replayFirstVisit(tab);
    }

    _syncPeriodChip() {
        const pct = this._state?.period_pct ?? 0;
        const sim = Boolean(this._state?.simulate_mode);
        const locked = Boolean(this._state?.is_locked);
        this._eChip.remove_style_class_name('attedno-demo-chip');
        this._eChip.remove_style_class_name('attedno-locked-chip');
        if (sim) {
            this._eChip.add_style_class_name('attedno-demo-chip');
            this._eChip.set_label('Demo · Go Live');
            this._eChip.visible = true;
        } else if (locked) {
            this._eChip.add_style_class_name('attedno-locked-chip');
            this._eChip.set_label('Paused · Locked');
            this._eChip.visible = true;
        } else {
            this._eChip.set_label(`Period · ${pct}%`);
            this._eChip.visible = true;
        }
    }

    _startEdgeWatcher() {
        this._stopEdgeWatcher();
        this._edgePollTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 90, () => {
            const mon = Main.layoutManager.primaryMonitor;
            if (!mon)
                return GLib.SOURCE_CONTINUE;
            const [px, py] = global.get_pointer();
            const centerX = mon.x + mon.width / 2;
            const inTopCenterEdge =
                py <= mon.y + 2 && Math.abs(px - centerX) <= 180;
            if (this._mode === 'closed' && inTopCenterEdge)
                this._openNotch();
            return GLib.SOURCE_CONTINUE;
        });
    }

    _stopEdgeWatcher() {
        if (this._edgePollTimer) {
            GLib.source_remove(this._edgePollTimer);
            this._edgePollTimer = 0;
        }
    }

    _onTriggerEnter() {
    }

    _onTriggerLeave() {
    }

    _onTriggerClick() {
        if (this._mode === 'expanded')
            this._closeNotch();
        else
            this._openNotch();
    }

    _draw1337Logo(cr, x, y, h = 23, alpha = 1.0) {
        const sc = h / 26;
        const t = 5.0 * sc;
        const c = 3.8 * sc;
        const gap = 4.6 * sc;
        cr.save();
        cr.setSourceRGBA(1, 1, 1, alpha);

        const draw3 = (ox, w) => {
            const hh = 26 * sc;
            cr.newPath();
            cr.moveTo(ox, y);
            cr.lineTo(ox + w - c, y);
            cr.lineTo(ox + w, y + c);
            cr.lineTo(ox + w, y + hh / 2 - 2.0 * sc);
            cr.lineTo(ox + w - 2.6 * sc, y + hh / 2);
            cr.lineTo(ox + w, y + hh / 2 + 2.0 * sc);
            cr.lineTo(ox + w, y + hh - c);
            cr.lineTo(ox + w - c, y + hh);
            cr.lineTo(ox, y + hh);
            cr.lineTo(ox, y + hh - t);
            cr.lineTo(ox + w - t, y + hh - t);
            cr.lineTo(ox + w - t, y + hh / 2 + t / 2);
            cr.lineTo(ox + 5.4 * sc, y + hh / 2 + t / 2);
            cr.lineTo(ox + 5.4 * sc, y + hh / 2 - t / 2);
            cr.lineTo(ox + w - t, y + hh / 2 - t / 2);
            cr.lineTo(ox + w - t, y + t);
            cr.lineTo(ox, y + t);
            cr.closePath();
            cr.fill();
        };

        const w1 = 12.2 * sc;
        const hh = 26 * sc;
        cr.newPath();
        cr.moveTo(x, y + 5.2 * sc);
        cr.lineTo(x + 5.6 * sc, y);
        cr.lineTo(x + w1, y);
        cr.lineTo(x + w1, y + hh);
        cr.lineTo(x + w1 - t, y + hh);
        cr.lineTo(x + w1 - t, y + 5.5 * sc);
        cr.lineTo(x + 2.2 * sc, y + 8.0 * sc);
        cr.closePath();
        cr.fill();

        const x2 = x + w1 + gap;
        const w3 = 17.5 * sc;
        draw3(x2, w3);

        const x3 = x2 + w3 + gap;
        draw3(x3, w3);

        const x4 = x3 + w3 + gap;
        const w7 = 18.0 * sc;
        cr.newPath();
        cr.moveTo(x4, y);
        cr.lineTo(x4 + w7, y);
        cr.lineTo(x4 + w7, y + t);
        cr.lineTo(x4 + 8.6 * sc, y + hh);
        cr.lineTo(x4 + 3.0 * sc, y + hh);
        cr.lineTo(x4 + 12.0 * sc, y + t);
        cr.lineTo(x4, y + t);
        cr.closePath();
        cr.fill();

        cr.restore();
    }

    _drawIntro(area) {
        const [w, h] = area.get_surface_size();
        if (w <= 2 || h <= 2)
            return;
        const cr = area.get_context();
        const t = Math.max(0, Math.min(1, this._introProgress));
        const cx = w / 2;
        const cy = h / 2;

        const pIn = Math.min(1, t / 0.18);
        const eIn = 1 - Math.pow(1 - pIn, 4);

        const pMove = Math.max(0, Math.min(1, (t - 0.28) / 0.20));
        const eMove = pMove < 0.5
            ? 8 * Math.pow(pMove, 4)
            : 1 - Math.pow(-2 * pMove + 2, 4) / 2;

        const pBar = Math.max(0, Math.min(1, (t - 0.43) / 0.12));
        const eBar = 1 - Math.pow(1 - pBar, 4);

        const pLogo = Math.max(0, Math.min(1, (t - 0.47) / 0.17));
        const eLogo = 1 - Math.pow(1 - pLogo, 4);

        const pOut = Math.max(0, Math.min(1, (t - 0.91) / 0.09));
        const eOut = 1 - (pOut * pOut * (3 - 2 * pOut));
        const scOut = 1 - 0.02 * (1 - eOut);

        cr.selectFontFace('Sans', Cairo.FontSlant.NORMAL, Cairo.FontWeight.BOLD);
        cr.setFontSize(27);
        const nExt = cr.textExtents('notch');
        const notchW = nExt.width;
        const logoH = 23;
        const logoW = (12.2 + 4.6 + 17.5 + 4.6 + 17.5 + 4.6 + 18.0) * (logoH / 26);
        const gapBar = 14;
        const totalW = notchW + gapBar + 2 + gapBar + logoW;

        const startNotchX = cx - notchW / 2;
        const finalNotchX = cx - totalW / 2;
        const curNotchX = startNotchX + (finalNotchX - startNotchX) * eMove;

        const sc = (0.92 + 0.08 * eIn) * scOut;
        cr.save();
        cr.translate(curNotchX + notchW / 2, cy);
        cr.scale(sc, sc);
        cr.setSourceRGBA(1, 1, 1, 0.98 * eIn * eOut);
        cr.moveTo(-notchW / 2 - nExt.xBearing, -(nExt.yBearing + nExt.height / 2));
        cr.showText('notch');
        cr.restore();

        if (eBar > 0.01) {
            const barX = finalNotchX + notchW + gapBar;
            const barH = 25 * eBar * scOut;
            cr.setLineCap(Cairo.LineCap.ROUND);
            cr.setLineWidth(2);
            cr.setSourceRGBA(1, 1, 1, 0.44 * eBar * eOut);
            cr.moveTo(barX, cy - barH / 2);
            cr.lineTo(barX, cy + barH / 2);
            cr.stroke();
        }

        if (eLogo > 0.01) {
            const logoX = finalNotchX + notchW + gapBar + 2 + gapBar + (1 - eLogo) * 16;
            const logoSc = (0.96 + 0.04 * eLogo) * scOut;
            this._draw1337Logo(cr, logoX, cy - (logoH * logoSc) / 2, logoH * logoSc, 0.98 * eLogo * eOut);
        }
        cr.$dispose();
    }

    _startIntro() {
        if (this._introTimer) {
            GLib.source_remove(this._introTimer);
            this._introTimer = 0;
        }
        this._introPlayed = true;
        this._introActive = true;
        this._introProgress = 0;
        this._introStart = GLib.get_monotonic_time();
        this._dashboardBox.remove_all_transitions();
        this._introArea.remove_all_transitions();
        this._dashboardBox.opacity = 0;
        this._introArea.opacity = 255;
        this._introArea.visible = true;
        this._introArea.queue_repaint();

        this._introTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 16, () => {
            const elapsedMs = (GLib.get_monotonic_time() - this._introStart) / 1000;
            const t = Math.min(1, Math.max(0, elapsedMs / 2650));
            this._introProgress = t;
            this._introArea?.queue_repaint();
            if (t >= 1) {
                this._introTimer = 0;
                this._finishIntro(true);
                return GLib.SOURCE_REMOVE;
            }
            return GLib.SOURCE_CONTINUE;
        });
    }

    _finishIntro(revealDashboard = true) {
        if (this._introTimer) {
            GLib.source_remove(this._introTimer);
            this._introTimer = 0;
        }
        if (!this._introActive) {
            this._dashboardBox.opacity = 255;
            this._introArea.visible = false;
            return;
        }
        this._introActive = false;
        this._introProgress = 1;
        this._dashboardBox.remove_all_transitions();
        this._introArea.remove_all_transitions();
        if (!revealDashboard || !this._animationsEnabled()) {
            this._introArea.visible = false;
            this._dashboardBox.opacity = 255;
            return;
        }
        this._introArea.ease({
            opacity: 0,
            duration: 200,
            mode: Clutter.AnimationMode.EASE_OUT_CUBIC,
            onComplete: () => {
                if (!this._introActive) {
                    this._introArea.visible = false;
                    this._introArea.opacity = 255;
                }
            },
        });
        this._dashboardBox.ease({
            opacity: 255,
            duration: 280,
            mode: Clutter.AnimationMode.EASE_OUT_CUBIC,
        });
        this._tabSeen.clear();
        this._tabSeen.add(this._activeTab);
        this._replayFirstVisit(this._activeTab);
    }

    _openNotch() {
        const wasClosing = this._mode === 'closed' && this._notch.visible;
        this._mode = 'expanded';
        this._expandedBox.visible = true;
        if (!wasClosing)
            this._tabSeen.clear();

        const mon = Main.layoutManager.primaryMonitor;
        const w = 452;
        const x = Math.round(mon.x + (mon.width - w) / 2);
        const y = mon.y + Main.panel.height - 1;

        this._notch.remove_all_transitions();
        this._notch.set_position(x, y);
        this._notch.set_pivot_point(0.5, 0.0);
        const curTab = this._activeTab || 'now';
        this._switchTab(curTab, true);
        this._tabSeen.add(curTab);
        const playBrandIntro = !wasClosing && this._animationsEnabled() && !this._introPlayed;

        if (!this._animationsEnabled()) {
            this._introArea.visible = false;
            this._dashboardBox.opacity = 255;
            this._notch.opacity = 255;
            this._notch.scale_y = 1.0;
            this._notch.translation_y = 0;
            this._notch.visible = true;
            this._animateMeters(this._state?.daily_progress ?? 0, (this._state?.period_pct ?? 0) / 100, false, 0);
        } else {
            if (!wasClosing) {
                this._notch.opacity = 0;
                this._notch.scale_y = 0.94;
                this._notch.translation_y = -8;
            }
            this._notch.visible = true;
            this._notch.ease({
                opacity: 255,
                scale_y: 1.0,
                translation_y: 0,
                duration: 180,
                mode: Clutter.AnimationMode.EASE_OUT_CUBIC,
            });
            if (playBrandIntro)
                this._startIntro();
            else if (!wasClosing)
                this._replayFirstVisit(curTab);
        }
        GLib.idle_add(GLib.PRIORITY_DEFAULT, () => {
            if (this._mode === 'expanded')
                this._positionTabIndicator(this._activeTab, false);
            return GLib.SOURCE_REMOVE;
        });

        this._installOutsideClickWatcher();
    }

    _closeNotch() {
        this._removeOutsideClickWatcher();
        this._finishIntro(false);
        this._mode = 'closed';
        if (!this._notch.visible) {
            this._tabSeen.clear();
            return;
        }
        this._notch.remove_all_transitions();
        if (!this._animationsEnabled()) {
            this._notch.visible = false;
            this._tabSeen.clear();
            return;
        }
        this._notch.set_pivot_point(0.5, 0.0);
        this._notch.ease({
            opacity: 0,
            scale_y: 0.94,
            translation_y: -6,
            duration: 140,
            mode: Clutter.AnimationMode.EASE_OUT_CUBIC,
            onComplete: () => {
                if (this._mode === 'closed') {
                    this._notch.visible = false;
                    this._notch.translation_y = 0;
                    this._tabSeen.clear();
                }
            },
        });
    }

    _installOutsideClickWatcher() {
        if (this._stageClickId)
            return;
        this._stageClickId = global.stage.connect('button-press-event', (_stage, ev) => {
            if (this._mode !== 'expanded')
                return Clutter.EVENT_PROPAGATE;
            const target = ev.get_source();
            if (target && (this._notch.contains(target) || this._trigger?.contains(target)))
                return Clutter.EVENT_PROPAGATE;
            this._closeNotch();
            return Clutter.EVENT_PROPAGATE;
        });
        this._stageKeyId = global.stage.connect('key-press-event', (_stage, ev) => {
            if (this._mode !== 'expanded')
                return Clutter.EVENT_PROPAGATE;
            const sym = ev.get_key_symbol();
            if (sym === Clutter.KEY_Escape) {
                this._closeNotch();
                return Clutter.EVENT_STOP;
            }
            if (this._introActive && (sym === Clutter.KEY_space || sym === Clutter.KEY_Return || sym === Clutter.KEY_KP_Enter)) {
                this._finishIntro(true);
                return Clutter.EVENT_STOP;
            }
            if (sym === Clutter.KEY_1) {
                this._finishIntro(true);
                this._switchTab('now');
                return Clutter.EVENT_STOP;
            }
            if (sym === Clutter.KEY_2) {
                this._finishIntro(true);
                this._switchTab('week');
                return Clutter.EVENT_STOP;
            }
            if (sym === Clutter.KEY_3) {
                this._finishIntro(true);
                this._switchTab('stats');
                return Clutter.EVENT_STOP;
            }
            if (sym === Clutter.KEY_4) {
                this._finishIntro(true);
                this._switchTab('sessions');
                return Clutter.EVENT_STOP;
            }
            if (sym === Clutter.KEY_5) {
                this._finishIntro(true);
                this._switchTab('profile');
                return Clutter.EVENT_STOP;
            }
            if (sym === Clutter.KEY_Left || sym === Clutter.KEY_bracketleft) {
                this._finishIntro(true);
                this._stepTab(-1);
                return Clutter.EVENT_STOP;
            }
            if (sym === Clutter.KEY_Right || sym === Clutter.KEY_bracketright) {
                this._finishIntro(true);
                this._stepTab(1);
                return Clutter.EVENT_STOP;
            }
            if (sym === Clutter.KEY_r || sym === Clutter.KEY_R) {
                this._call('SyncNow');
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
    }

    _removeOutsideClickWatcher() {
        if (this._stageClickId) {
            global.stage.disconnect(this._stageClickId);
            this._stageClickId = 0;
        }
        if (this._stageKeyId) {
            global.stage.disconnect(this._stageKeyId);
            this._stageKeyId = 0;
        }
    }

    _studentHash(seedText) {
        let h = 2166136261 >>> 0;
        const s = String(seedText || 'student').trim().toLowerCase();
        for (let i = 0; i < s.length; i++) {
            h ^= s.charCodeAt(i);
            h = Math.imul(h, 16777619) >>> 0;
        }
        return h >>> 0;
    }

    _drawNotchMesh(area) {
        const alpha = this._profileBgAlpha ?? 0;
        if (alpha <= 0.004)
            return;
        const [w, h] = area.get_surface_size();
        if (w <= 2 || h <= 2)
            return;

        const palettes = [
            [[0.028, 0.355, 0.200], [[0.290, 0.870, 0.480], [0.200, 0.800, 0.420], [0.140, 0.720, 0.380]], [0.015, 0.200, 0.140]],
            [[0.035, 0.195, 0.490], [[0.220, 0.620, 0.980], [0.140, 0.480, 0.920], [0.180, 0.720, 0.960]], [0.020, 0.095, 0.300]],
            [[0.240, 0.085, 0.440], [[0.660, 0.360, 0.960], [0.520, 0.240, 0.880], [0.760, 0.440, 0.920]], [0.130, 0.040, 0.260]],
            [[0.420, 0.065, 0.145], [[0.920, 0.280, 0.420], [0.820, 0.180, 0.320], [0.960, 0.400, 0.360]], [0.230, 0.025, 0.080]],
            [[0.025, 0.310, 0.365], [[0.140, 0.820, 0.780], [0.100, 0.700, 0.860], [0.240, 0.880, 0.720]], [0.012, 0.170, 0.220]],
            [[0.440, 0.165, 0.055], [[0.950, 0.500, 0.180], [0.880, 0.360, 0.140], [0.960, 0.620, 0.240]], [0.240, 0.075, 0.025]],
            [[0.085, 0.115, 0.420], [[0.360, 0.450, 0.980], [0.260, 0.340, 0.920], [0.480, 0.400, 0.960]], [0.040, 0.055, 0.240]],
            [[0.380, 0.065, 0.295], [[0.880, 0.280, 0.680], [0.760, 0.180, 0.560], [0.940, 0.420, 0.640]], [0.200, 0.025, 0.165]],
            [[0.160, 0.315, 0.075], [[0.520, 0.800, 0.240], [0.380, 0.720, 0.200], [0.620, 0.840, 0.300]], [0.085, 0.180, 0.040]],
            [[0.085, 0.215, 0.315], [[0.280, 0.660, 0.840], [0.200, 0.520, 0.760], [0.380, 0.740, 0.820]], [0.040, 0.115, 0.190]],
        ];
        const login = this._state?.profile?.login || this._state?.username || 'student';
        const hval = this._studentHash(login);
        const [baseRgb, waves, ridge] = palettes[hval % palettes.length];
        const jx = (((hval >>> 8) & 0xFF) / 255 - 0.5) * 0.16;
        const jy = (((hval >>> 16) & 0xFF) / 255 - 0.5) * 0.14;

        const cr = area.get_context();
        const r = Math.min(24, w / 2, h / 2);
        cr.save();
        cr.newSubPath();
        cr.moveTo(0, 0);
        cr.lineTo(w, 0);
        cr.lineTo(w, h - r);
        cr.arc(w - r, h - r, r, 0, Math.PI / 2);
        cr.lineTo(r, h);
        cr.arc(r, h - r, r, Math.PI / 2, Math.PI);
        cr.closePath();
        cr.clip();

        cr.setSourceRGB(0, 0, 0);
        cr.paint();

        if (alpha < 0.999)
            cr.pushGroup();

        cr.setSourceRGB(baseRgb[0], baseRgb[1], baseRgb[2]);
        cr.paint();

        const diag = Math.max(w, h);
        const [w0, w1, w2] = waves;
        const blobs = [
            [w * (0.10 + jx), h * (0.34 + jy), diag * 0.64, [...w0, 0.88], [...baseRgb, 0.0]],
            [w * (0.56 - jx * 0.6), h * (0.76 - jy * 0.6), diag * 0.68, [...w1, 0.82], [...baseRgb, 0.0]],
            [w * (0.92 + jx * 0.4), h * (0.58 + jy * 0.7), diag * 0.58, [...w2, 0.78], [...baseRgb, 0.0]],
            [w * (0.80 - jx * 0.7), h * (0.14 - jy * 0.5), diag * 0.64, [...ridge, 0.88], [...ridge, 0.0]],
            [w * (0.44 + jx * 0.5), h * (0.44 - jy * 0.5), diag * 0.48, [...ridge, 0.66], [...ridge, 0.0]],
            [w * (0.18 - jx * 0.4), h * (0.05 + jy * 0.4), diag * 0.42, [...ridge, 0.68], [...ridge, 0.0]],
        ];
        for (const [cx, cy, rad, c0, c1] of blobs) {
            const pat = new Cairo.RadialGradient(cx, cy, 0, cx, cy, rad);
            pat.addColorStopRGBA(0.0, c0[0], c0[1], c0[2], c0[3]);
            pat.addColorStopRGBA(0.55, c0[0], c0[1], c0[2], c0[3] * 0.45);
            pat.addColorStopRGBA(1.0, c1[0], c1[1], c1[2], c1[3]);
            cr.setSource(pat);
            cr.paint();
        }

        const sheen = new Cairo.LinearGradient(0, 0, 0, h);
        sheen.addColorStopRGBA(0.0, 1, 1, 1, 0.10);
        sheen.addColorStopRGBA(0.45, 1, 1, 1, 0.00);
        sheen.addColorStopRGBA(1.0, 0, 0, 0, 0.14);
        cr.setSource(sheen);
        cr.paint();

        if (alpha < 0.999) {
            cr.popGroupToSource();
            cr.paintWithAlpha(alpha);
        }
        cr.restore();
        cr.$dispose();
    }

    _drawBadgeRing(area, lineW, fontSize) {
        const [w, h] = area.get_surface_size();
        const cr = area.get_context();
        const cx = w / 2;
        const cy = h / 2;
        const r = Math.min(w, h) / 2 - 4;
        const rawP = Math.max(0, Math.min(1, this._state?.daily_progress ?? 0));
        const p = (area === this._eRing && this._notch?.visible)
            ? Math.max(0, Math.min(1, this._mDaily ?? rawP))
            : rawP;
        const pct = `${this._state?.daily_pct ?? 0}`;

        cr.setLineCap(Cairo.LineCap.ROUND);
        cr.setLineWidth(lineW);
        cr.setSourceRGBA(1, 1, 1, 0.16);
        cr.arc(cx, cy, r, 0, 2 * Math.PI);
        cr.stroke();

        if (p > 0.01) {
            if (this._state?.status === 'locked')
                cr.setSourceRGBA(...AMBER, 0.98);
            else if (this._state?.status === 'done')
                cr.setSourceRGBA(...MINT, 0.98);
            else
                cr.setSourceRGBA(1, 1, 1, 0.96);
            cr.arc(cx, cy, r, -Math.PI / 2, -Math.PI / 2 + 2 * Math.PI * p);
            cr.stroke();
        }
        cr.selectFontFace('Sans', Cairo.FontSlant.NORMAL, Cairo.FontWeight.BOLD);
        cr.setFontSize(fontSize);
        const ext = cr.textExtents(pct);
        cr.setSourceRGBA(1, 1, 1, 0.98);
        cr.moveTo(cx - ext.width / 2 - ext.xBearing, cy + ext.height / 2 - 1);
        cr.showText(pct);
        cr.$dispose();
    }

    _drawTickRuler(area) {
        const [w] = area.get_surface_size();
        const cr = area.get_context();
        const n = 22;
        const tickW = 4.5;
        const gap = (w - n * tickW) / Math.max(1, n - 1);
        const curDaily = Math.max(0, Math.min(1, this._mDaily ?? (this._state?.daily_progress ?? 0)));
        const lit = Math.round(curDaily * n);
        const [r, g, b] = statusRgb(this._state?.status ?? 'active');
        for (let i = 0; i < n; i++) {
            const x = i * (tickW + gap);
            const alpha = Math.min(i, n - 1 - i) === 0 ? 0.35 : 1.0;
            roundedRect(cr, x, 5, tickW, 19, tickW / 2);
            cr.setSourceRGBA(...(i < lit ? [r, g, b, 0.95 * alpha] : [1, 1, 1, 0.17 * alpha]));
            cr.fill();
        }
        cr.$dispose();
    }

    _drawCapsuleBar(area) {
        const p = Math.max(0, Math.min(1, this._mPeriod ?? ((this._state?.period_pct ?? 0) / 100)));
        const rightTxt = `${this._state?.period_pct ?? 0}% · ${this._state?.period_net_hm ?? '0h'} / ${this._state?.period_target_h ?? 30}h`;
        this._paintCapsule(area, p, 'Period', rightTxt);
    }

    _drawTodayCapsuleBar(area) {
        const p = Math.max(0, Math.min(1, this._mDaily ?? (this._state?.daily_progress ?? 0)));
        let rightTxt = `${this._state?.daily_remaining_hm ?? '0m'} left`;
        if (this._state?.is_locked)
            rightTxt = 'Paused';
        else if (this._state?.is_off_day)
            rightTxt = 'Off Day';
        else if (this._state?.daily_reached)
            rightTxt = 'Goal Reached';
        this._paintCapsule(area, p, 'Today', rightTxt);
    }

    _paintCapsule(area, p, leftTxt, rightTxt) {
        const [w, h] = area.get_surface_size();
        const cr = area.get_context();
        cr.selectFontFace('Sans', Cairo.FontSlant.NORMAL, Cairo.FontWeight.BOLD);
        cr.setFontSize(10.5);
        const le = cr.textExtents(leftTxt);
        const leftEnd = 10 + le.width + 10;
        const re = cr.textExtents(rightTxt);
        const rightStart = w - re.width - 10 - 8;

        roundedRect(cr, 0, 0, w, h, 12);
        cr.setSourceRGBA(1, 1, 1, 0.08);
        cr.fill();
        if (p > 0.02) {
            const fw = Math.max(h, w * p);
            roundedRect(cr, 0, 0, fw, h, 12);
            cr.setSourceRGBA(1, 1, 1, 0.16);
            cr.fill();
            const tx = fw - 9;
            if (tx >= leftEnd && tx <= rightStart) {
                cr.setLineCap(Cairo.LineCap.ROUND);
                cr.setLineWidth(2.2);
                cr.setSourceRGBA(1, 1, 1, 0.92);
                cr.moveTo(tx, 7);
                cr.lineTo(tx, h - 7);
                cr.stroke();
            }
        }
        cr.setSourceRGBA(1, 1, 1, 0.92);
        cr.moveTo(10, h / 2 + le.height / 2 - 1);
        cr.showText(leftTxt);
        cr.moveTo(w - re.width - 10 - re.xBearing, h / 2 + re.height / 2 - 1);
        cr.showText(rightTxt);
        cr.$dispose();
    }

    _drawWeekStrip(area) {
        const [w] = area.get_surface_size();
        const cr = area.get_context();
        const days = this._state?.days ?? [];
        if (days.length === 0) {
            cr.$dispose();
            return;
        }
        const n = days.length;
        const gap = 5;
        const tileW = (w - gap * (n - 1)) / n;
        const letters = ['M', 'T', 'W', 'T', 'F', 'S', 'S'];
        for (let i = 0; i < n; i++) {
            const d = days[i];
            const x = i * (tileW + gap);
            const isToday = d.status === 'active';
            const isHover = i === (this._hoverWeekIdx ?? -1);
            const ty = isToday ? 1 : 5;
            const th = isToday ? 50 : 40;
            roundedRect(cr, x, ty, tileW, th, 10);
            cr.setSourceRGBA(1, 1, 1, isHover ? 0.16 : (isToday ? 0.15 : (d.status === 'completed' ? 0.08 : 0.04)));
            cr.fillPreserve();
            if (isHover) {
                cr.setLineWidth(1.0);
                cr.setSourceRGBA(1, 1, 1, 0.34);
                cr.stroke();
            } else {
                cr.newPath();
            }

            let wd = i;
            try {
                wd = (new Date(`${d.date_iso}T12:00:00`).getDay() + 6) % 7;
            } catch (_e) {}
            const wdTxt = letters[wd] ?? `${i + 1}`;
            cr.selectFontFace('Sans', Cairo.FontSlant.NORMAL, Cairo.FontWeight.BOLD);
            cr.setFontSize(9);
            const we = cr.textExtents(wdTxt);
            const tx = x + tileW / 2 - we.width / 2 - (isToday ? 4 : 0);
            cr.setSourceRGBA(1, 1, 1, isToday ? 0.80 : 0.50);
            cr.moveTo(tx, ty + 14);
            cr.showText(wdTxt);
            if (isToday) {
                cr.setSourceRGBA(...CORAL, 1.0);
                cr.arc(tx + we.width + 5, ty + 10.5, 2.8, 0, 2 * Math.PI);
                cr.fill();
            }
            const vTxt = d.hours >= 0.1 ? `${d.hours.toFixed(1)}` : (d.status === 'off_day' ? 'Off' : '·');
            cr.setFontSize(isToday ? 12 : 10);
            const ve = cr.textExtents(vTxt);
            cr.setSourceRGBA(1, 1, 1, isToday || d.hours > 0 ? 0.96 : 0.35);
            cr.moveTo(x + tileW / 2 - ve.width / 2 - ve.xBearing, ty + (isToday ? 35 : 30));
            cr.showText(vTxt);
        }
        cr.$dispose();
    }

    _drawDualGauge(area) {
        const [w, h] = area.get_surface_size();
        const cr = area.get_context();
        const cx = w / 2;
        const cy = h - 10;
        const startA = Math.PI * 0.90;
        const endA = Math.PI * 2.10;
        const sweep = endA - startA;
        const outerP = Math.max(0, Math.min(1, this._mPeriod ?? ((this._state?.period_pct ?? 0) / 100)));
        const innerP = Math.max(0, Math.min(1, this._mStatsIn ?? (this._state?.daily_progress ?? 0)));

        cr.setLineCap(Cairo.LineCap.ROUND);
        cr.setLineWidth(7.5);
        cr.setSourceRGBA(1, 1, 1, 0.08);
        cr.arc(cx, cy, 56, startA, endA);
        cr.stroke();
        if (outerP > 0.01) {
            cr.setSourceRGBA(...AMBER, 0.96);
            cr.arc(cx, cy, 56, startA, startA + sweep * outerP);
            cr.stroke();
        }
        cr.setSourceRGBA(1, 1, 1, 0.08);
        cr.arc(cx, cy, 41, startA, endA);
        cr.stroke();
        if (innerP > 0.01) {
            cr.setSourceRGBA(...MAGENTA, 0.96);
            cr.arc(cx, cy, 41, startA, startA + sweep * innerP);
            cr.stroke();
        }
        const txt = `${this._state?.period_pct ?? 0}%`;
        cr.selectFontFace('Sans', Cairo.FontSlant.NORMAL, Cairo.FontWeight.BOLD);
        cr.setFontSize(22);
        const ext = cr.textExtents(txt);
        cr.setSourceRGBA(1, 1, 1, 0.98);
        cr.moveTo(cx - ext.width / 2 - ext.xBearing, cy - 6);
        cr.showText(txt);
        cr.$dispose();
    }

    _call(name, variant = null) {
        if (!this._proxy)
            return;
        try {
            this._proxy.call(name, variant, Gio.DBusCallFlags.NONE, -1, null, null);
        } catch (_e) {}
    }

    _syncInitial() {
        if (!this._proxy)
            return;
        try {
            this._proxy.call('RegisterExtension', new GLib.Variant('(b)', [true]), Gio.DBusCallFlags.NONE, -1, null, null);
            this._proxy.call('RegisterIdleFlash', new GLib.Variant('(b)', [true]), Gio.DBusCallFlags.NONE, -1, null, null);
            this._proxy.call('GetState', null, Gio.DBusCallFlags.NONE, -1, null, (p, res) => {
                try {
                    const [jsonStr] = p.call_finish(res).deep_unpack();
                    this._onStateJson(jsonStr);
                } catch (_e) {}
            });
        } catch (_e) {}
    }

    _onStateJson(jsonStr) {
        try {
            const st = JSON.parse(jsonStr);
            this._state = st;
            if (st.panel_position && st.panel_position !== this._panelPos)
                this._spawnTrigger(st.panel_position);
            this._trigger?.applyState(st);

            let etaPart = st.eta_clock ? `ends ${st.eta_clock}` : (st.status_label || '');
            let leftLine = `${st.daily_remaining_hm} left · ${etaPart}`;
            if (st.is_locked) {
                etaPart = 'Paused · Unlock to resume';
                leftLine = `${st.daily_remaining_hm} left · Paused`;
            } else if (st.is_off_day) {
                etaPart = 'Off Day · Rest day';
                leftLine = 'Off Day';
            }

            this._syncPeriodChip();
            const dPct = Math.round(Math.min(1, Math.max(0, st.daily_progress ?? 0)) * 100);
            this._stLegPeriod.set_text(`Period ${st.period_pct ?? 0}%`);
            this._stLegToday.set_text(`Today ${st.is_off_day ? 0 : dPct}%`);
            const heroEta = (st.eta_clock && !st.is_locked && !st.is_off_day) ? ` · ends ${st.eta_clock}` : '';
            this._eKicker.set_text(`${st.status_label} ●${heroEta}`);
            this._eClock.set_text(st.today_hms || '00:00:00');
            if (st.is_locked)
                this._eCredit.set_text('● Paused');
            else if (st.is_off_day)
                this._eCredit.set_text('Off Day');
            else if (st.next_hour_in_hm && st.next_hour_in_hm !== '0m')
                this._eCredit.set_text(`${st.recorded_hours ?? 0}h · +1h in ${st.next_hour_in_hm}`);
            else
                this._eCredit.set_text(`${st.recorded_hours ?? 0}h credited`);

            this._lOff.remove_style_class_name('attedno-off-active');
            if (st.is_off_day) {
                this._lOff.add_style_class_name('attedno-off-active');
                this._lOff.set_label('✓ Off Day');
            } else {
                this._lOff.set_label('Off Day');
            }

            if (st.is_off_day)
                this._rnMeta.set_text('Off Day');
            else
                this._rnMeta.set_text(`Goal: ${st.daily_target_hm || '0m'}`);

            this._intraBtn.set_label(`${st.intra_linked ? '●' : '○'} 42 Intra · ${st.intra_today_hm}`);
            this._attBtn.set_label(`${st.attendo_linked ? '●' : '○'} Attendo · ${st.attendo_period_hm}`);
            this._posBtn.set_label(this._panelPos === 'center' ? 'Near Battery' : 'Near Clock');

            const wdNote = st.workdays_left > 0 ? ` · ${st.workdays_left} workdays left` : '';
            this._stPeriod.set_text(`Attendo Period · ${st.period_range}${wdNote}`);
            this._stNet.val.set_text(st.period_net_hm || '0h');
            this._stCred.val.set_text(
                st.period_remaining_hm && st.period_remaining_hm !== '0m' && st.period_remaining_hm !== '0h'
                    ? `${st.daily_pace_hm || '0m'}/d`
                    : 'Target Met'
            );
            this._stRem.val.set_text(st.period_remaining_hm || '30h');

            this._rsSum.set_text(`Week ${st.week_hm} · Month ${st.month_hm}`);
            this._rsList.destroy_all_children();
            const colors = ['#7480FA', '#F5B041', '#EB5C70', '#4FB3FF'];
            const sessions = (st.sessions || []).slice(0, 4);
            if (sessions.length === 0) {
                const row = new St.BoxLayout({style_class: 'attedno-row-item', y_align: Clutter.ActorAlign.CENTER});
                const dot = new St.Widget({
                    style: 'width: 10px; height: 10px; border-radius: 999px; border: 2px solid rgba(255,255,255,0.32);',
                });
                const lbl = new St.Label({
                    text: 'No active session',
                    style_class: 'attedno-sub',
                    x_expand: true,
                });
                const tm = new St.Label({text: (st.profile?.location || 'Offline'), style_class: 'attedno-sub'});
                row.add_child(dot);
                row.add_child(lbl);
                row.add_child(tm);
                this._rsList.add_child(row);
            }
            for (let i = 0; i < sessions.length; i++) {
                const s = sessions[i];
                const row = new St.BoxLayout({style_class: 'attedno-row-item', y_align: Clutter.ActorAlign.CENTER});
                const dot = new St.Widget({
                    style: `width: 10px; height: 10px; border-radius: 999px; border: 2px solid ${colors[i % colors.length]};`,
                });
                const hostShort = s.host_short || (s.host ? String(s.host).split('.')[0] : 'campus');
                const lbl = new St.Label({
                    text: `${s.date_label} · ${hostShort}${s.is_live ? ' · Live' : ''}`,
                    style_class: 'attedno-sub',
                    x_expand: true,
                });
                const tm = new St.Label({text: s.net_compact, style_class: 'attedno-sub'});
                row.add_child(dot);
                row.add_child(lbl);
                row.add_child(tm);
                this._rsList.add_child(row);
            }

            this._animateMeters(st.daily_progress ?? 0, (st.period_pct ?? 0) / 100, false, 220);
            this._weekStrip.queue_repaint();
            this._notchBgArea.queue_repaint();

            const prof = st.profile || {};
            const dName = prof.display_name || st.username || 'Student';
            const login = prof.login || st.username || 'student';
            const loc = prof.location || '';
            this._prName.set_text(dName);
            if (loc)
                this._prHandle.set_text(st.is_locked ? `@${login} · Paused · ${loc}` : `@${login} · ● ${loc}`);
            else
                this._prHandle.set_text(`@${login} · ○ No active session`);
            this._prLinkBtn.set_label((st.intra_linked || st.simulate_mode) ? '↻ Sync' : 'Connect');
            this._prLvl.val.set_text(
                prof.level !== null && prof.level !== undefined ? Number(prof.level).toFixed(2) : '—'
            );
            this._prCohort.val.set_text(prof.cohort || '—');
            this._prCampus.val.set_text(String(prof.campus || '1337').replace('1337 ', ''));
            this._prCtaLbl.set_text((st.intra_linked || st.simulate_mode) ? 'Open 42 Intra' : 'Sign in with 42 Intra');
            if (prof.avatar_path && GLib.file_test(prof.avatar_path, GLib.FileTest.EXISTS)) {
                this._prAvatarInit.visible = false;
                this._prAvatarBin.set_style(
                    `background-image: url("file://${prof.avatar_path}"); background-size: cover;`
                );
            } else {
                const words = String(dName).replace(/-/g, ' ').trim().split(/\s+/);
                const init = words.length >= 2
                    ? `${words[0][0]}${words[1][0]}`.toUpperCase()
                    : String(dName).slice(0, 2).toUpperCase();
                this._prAvatarInit.set_text(init || '42');
                this._prAvatarInit.visible = true;
                this._prAvatarBin.set_style('');
            }
        } catch (_e) {}
    }

    _clearScreenFlash() {
        if (this._flashTimer) {
            GLib.source_remove(this._flashTimer);
            this._flashTimer = 0;
        }
        if (this._flashActors) {
            for (const actor of this._flashActors) {
                try {
                    actor.remove_all_transitions();
                    actor.destroy();
                } catch (_e) {}
            }
            this._flashActors = [];
        }
    }

    _triggerScreenFlash(colorHex, opacity, durationSec = 15.0) {
        this._clearScreenFlash();
        const rawHex = String(colorHex || '').trim();
        const safeHex = /^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$/.test(rawHex) ? rawHex : '#FBD876';
        const clamped = Math.max(0.65, Math.min(0.95, Number(opacity) || 0.82));
        const peakByte = Math.round(255 * clamped);
        const durationMs = Math.max(1000, Math.min(60000, (Number(durationSec) || 15.0) * 1000));
        const monitors = Main.layoutManager.monitors || [];
        if (monitors.length === 0)
            return;

        for (const mon of monitors) {
            const overlay = new St.Widget({
                reactive: false,
                x: mon.x,
                y: mon.y,
                width: mon.width,
                height: mon.height,
                opacity: 0,
                style: `background-color: ${safeHex};`,
            });
            Main.layoutManager.uiGroup.add_child(overlay);
            this._flashActors.push(overlay);
        }

        const startUs = GLib.get_monotonic_time();
        this._flashTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 16, () => {
            const elapsedMs = (GLib.get_monotonic_time() - startUs) / 1000.0;
            if (elapsedMs >= durationMs || !this._flashActors || this._flashActors.length === 0) {
                this._flashTimer = 0;
                this._clearScreenFlash();
                return GLib.SOURCE_REMOVE;
            }

            // 1.0s rhythmic flash cycle: 160ms rise -> 240ms hold -> 420ms fade -> 180ms pause
            const cycle = elapsedMs % 1000.0;
            let level = 0.0;
            if (cycle < 160.0) {
                const p = cycle / 160.0;
                level = 1.0 - Math.pow(1.0 - p, 3);
            } else if (cycle < 400.0) {
                level = 1.0;
            } else if (cycle < 820.0) {
                const p = (cycle - 400.0) / 420.0;
                level = 1.0 - (1.0 - Math.pow(1.0 - p, 3));
            }
            const alphaByte = Math.max(0, Math.min(255, Math.round(peakByte * level)));
            for (const actor of this._flashActors)
                actor.opacity = alphaByte;
            return GLib.SOURCE_CONTINUE;
        });
    }

    disable() {
        this._clearScreenFlash();
        this._stopEdgeWatcher();
        if (this._bgAnimTimer) {
            GLib.source_remove(this._bgAnimTimer);
            this._bgAnimTimer = 0;
        }
        if (this._meterAnimTimer) {
            GLib.source_remove(this._meterAnimTimer);
            this._meterAnimTimer = 0;
        }
        if (this._introTimer) {
            GLib.source_remove(this._introTimer);
            this._introTimer = 0;
        }
        this._removeOutsideClickWatcher();
        if (this._proxy) {
            try {
                if (this._proxy.g_name_owner) {
                    this._proxy.call('RegisterIdleFlash', new GLib.Variant('(b)', [false]), Gio.DBusCallFlags.NONE, -1, null, null);
                    this._proxy.call('RegisterExtension', new GLib.Variant('(b)', [false]), Gio.DBusCallFlags.NONE, -1, null, null);
                }
            } catch (_e) {}
            if (this._signalId)
                this._proxy.disconnectSignal(this._signalId);
            if (this._toggleSigId)
                this._proxy.disconnectSignal(this._toggleSigId);
            if (this._idleSigId)
                this._proxy.disconnectSignal(this._idleSigId);
            if (this._idleStopSigId)
                this._proxy.disconnectSignal(this._idleStopSigId);
            this._signalId = 0;
            this._toggleSigId = 0;
            this._idleSigId = 0;
            this._idleStopSigId = 0;
            if (this._ownerId)
                this._proxy.disconnect(this._ownerId);
            this._proxy = null;
        }
        if (this._notch) {
            Main.layoutManager.removeChrome(this._notch);
            this._notch.destroy();
            this._notch = null;
        }
        if (this._trigger) {
            this._trigger.destroy();
            this._trigger = null;
        }
    }
}

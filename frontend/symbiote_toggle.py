import streamlit as st

APPLIANCE_ICON_KEYS = {
    "Fan": "fan",
    "Light": "lightbulb",
    "TV": "tv",
    "Refrigerator": "refrigerator",
    "Washing Machine": "washing-machine",
    "AC": "air-vent",
}

_SYMBIOTE_HTML = """
<div class="sym-mount"></div>
"""

_SYMBIOTE_CSS = """
.sym-mount {
    width: 100%;
    box-sizing: border-box;
}
.sym-card {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    width: 100%;
    box-sizing: border-box;
    padding: 8px 10px;
    border-radius: 14px;
    border: 1px solid var(--st-border-color, rgba(161, 161, 170, 0.26));
    background: var(--st-secondary-background-color, #131926);
    color: var(--st-text-color, #f1f5f9);
    font-family: var(--st-font, "Inter", system-ui, sans-serif);
    cursor: pointer;
    user-select: none;
    transition:
        transform 0.2s ease,
        border-color 0.28s ease,
        box-shadow 0.32s ease,
        background 0.32s ease;
}
.sym-card:hover {
    transform: translateY(-1px);
    border-color: rgba(113, 113, 122, 0.55);
    box-shadow: 0 6px 18px rgba(0, 0, 0, 0.14);
}
.sym-card:focus-visible {
    outline: 2px solid var(--st-text-color, #52525b);
    outline-offset: 2px;
}
.sym-card.is-on {
    border-color: rgba(113, 113, 122, 0.6);
    box-shadow: 0 6px 20px rgba(0, 0, 0, 0.2);
}
.sym-card.is-dark:not(.is-on) {
    background: #182A24;
    border-color: #2A433A;
}
.sym-card.is-dark:not(.is-on):hover {
    background: #1E352D;
    border-color: #3B5C50;
}
.sym-card.is-dark.is-on {
    background: var(--st-secondary-background-color, #16231F);
    border-color: #68B89E;
}

.sym-left {
    display: flex;
    align-items: center;
    gap: 9px;
    min-width: 0;
    flex: 1;
}
.sym-icon-box {
    width: 34px;
    height: 34px;
    border-radius: 10px;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
    background: rgba(148, 163, 184, 0.12);
    color: var(--st-text-color, #cbd5e1);
    transition: background 0.35s ease, color 0.35s ease, box-shadow 0.35s ease;
}
.sym-icon-svg {
    width: 18px;
    height: 18px;
    display: block;
    transition: transform 0.35s ease;
}
.sym-card.is-on .sym-icon-box {
    background: #090b10;
    color: #fafafa;
    box-shadow:
        inset 0 1px 1px rgba(255, 255, 255, 0.2),
        0 4px 12px rgba(0, 0, 0, 0.28);
}
.sym-card.is-on[data-icon="fan"] .sym-icon-svg {
    animation: sym-spin 1.25s linear infinite;
}
@keyframes sym-spin {
    from { transform: rotate(0deg); }
    to { transform: rotate(360deg); }
}

.sym-meta {
    display: flex;
    flex-direction: column;
    gap: 2px;
    min-width: 0;
}
.sym-name {
    font-size: 0.83rem;
    font-weight: 600;
    line-height: 1.25;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}
.sym-sub {
    font-size: 0.72rem;
    opacity: 0.65;
    line-height: 1.2;
    font-variant-numeric: tabular-nums;
}
.sym-card.is-on .sym-sub {
    opacity: 0.88;
    font-weight: 600;
    color: var(--st-text-color, #18181b);
}

.sym-switch {
    position: relative;
    width: 62px;
    height: 32px;
    flex-shrink: 0;
}
.sym-track {
    position: relative;
    width: 62px;
    height: 32px;
    border-radius: 999px;
    overflow: hidden;
    background: linear-gradient(180deg, #E2DFD7 0%, #F1EFE9 55%, #F8F7F4 100%);
    box-shadow:
        inset 0 2px 5px rgba(28, 36, 33, 0.2),
        inset 0 -1px 2px rgba(255, 255, 255, 0.85),
        0 1px 2px rgba(0, 0, 0, 0.14);
}
.sym-card.is-dark .sym-track {
    background: linear-gradient(180deg, #0A100F 0%, #0E1614 55%, #16231F 100%);
    box-shadow:
        inset 0 2px 6px rgba(0, 0, 0, 0.72),
        inset 0 -1px 1px rgba(236, 242, 239, 0.08),
        0 0 0 1px #283D36;
}
.sym-goo-svg {
    position: absolute;
    inset: 0;
    width: 62px;
    height: 32px;
    display: block;
    pointer-events: none;
}
.sym-blob {
    fill: #050608;
    transform-box: fill-box;
    transform-origin: center;
    transition: transform 0.56s cubic-bezier(0.34, 1.35, 0.64, 1);
}
.sym-blob-1 { transform: translateX(28px) scale(0.05); transition-delay: 80ms; }
.sym-blob-2 { transform: translateX(18px) scale(0.05); transition-delay: 50ms; }
.sym-blob-3 { transform: translateX(8px) scale(0.05); transition-delay: 25ms; }
.sym-blob-4 { transform: translateX(0px) scale(0.05); transition-delay: 0ms; }

.sym-card.is-on .sym-blob-1 { transform: translateX(0) scale(1.32); transition-delay: 110ms; }
.sym-card.is-on .sym-blob-2 { transform: translateX(0) scale(1.4); transition-delay: 70ms; }
.sym-card.is-on .sym-blob-3 { transform: translateX(0) scale(1.4); transition-delay: 35ms; }
.sym-card.is-on .sym-blob-4 { transform: translateX(0) scale(1.34); transition-delay: 0ms; }

.sym-gloss {
    position: absolute;
    inset: 0;
    border-radius: 999px;
    background:
        linear-gradient(112deg, rgba(255, 255, 255, 0.24) 0%, rgba(255, 255, 255, 0.04) 36%, transparent 62%),
        radial-gradient(ellipse at 28% 28%, rgba(255, 255, 255, 0.16), transparent 55%),
        linear-gradient(172deg, transparent 42%, rgba(255, 255, 255, 0.14) 48%, transparent 54%);
    opacity: 0;
    transition: opacity 0.42s ease;
    pointer-events: none;
}
.sym-card.is-on .sym-gloss {
    opacity: 1;
}

.sym-drip {
    position: absolute;
    right: 11px;
    bottom: -4px;
    width: 7px;
    height: 7px;
    border-radius: 50% 50% 60% 40%;
    background: radial-gradient(circle at 35% 35%, #2c313c, #040507 75%);
    box-shadow: 0 2px 4px rgba(0, 0, 0, 0.55);
    opacity: 0;
    transform: translateY(-4px) scale(0.3);
    transition: opacity 0.35s ease, transform 0.45s cubic-bezier(0.34, 1.56, 0.64, 1);
    pointer-events: none;
}
.sym-card.is-on .sym-drip {
    opacity: 1;
    transform: translateY(0) scale(1);
    transition-delay: 140ms;
}

.sym-knob {
    position: absolute;
    top: 4px;
    left: 4px;
    width: 24px;
    height: 24px;
    border-radius: 50%;
    background: radial-gradient(circle at 32% 28%, #FFFFFF 0%, #F1EFE9 62%, #D6D3C9 100%);
    box-shadow:
        0 2px 6px rgba(28, 36, 33, 0.28),
        inset 0 -1px 2px rgba(140, 138, 128, 0.35);
    transition:
        transform 0.48s cubic-bezier(0.34, 1.32, 0.64, 1),
        background 0.35s ease,
        box-shadow 0.35s ease;
    pointer-events: none;
}
.sym-card.is-dark:not(.is-on) .sym-knob {
    background: radial-gradient(circle at 32% 28%, #98B8AC 0%, #5E9E89 58%, #345C4F 100%);
    box-shadow:
        0 2px 6px rgba(0, 0, 0, 0.65),
        inset 0 1px 1px rgba(234, 236, 233, 0.35);
}
.sym-card.is-on .sym-knob {
    transform: translateX(30px);
    background: radial-gradient(circle at 30% 26%, #4b5563 0%, #11131a 46%, #030406 100%);
    box-shadow:
        0 2px 8px rgba(0, 0, 0, 0.72),
        inset 0 1px 2px rgba(255, 255, 255, 0.34);
}
@media (prefers-reduced-motion: reduce) {
    .sym-card,
    .sym-icon-box,
    .sym-icon-svg,
    .sym-blob,
    .sym-gloss,
    .sym-drip,
    .sym-knob {
        transition: none;
    }
    .sym-card:hover {
        transform: none;
    }
    .sym-card.is-on[data-icon="fan"] .sym-icon-svg {
        animation: none;
    }
}
"""

_SYMBIOTE_JS = """
const ICON_PATHS = {
  fan: '<path d="M10.827 16.379a6.082 6.082 0 0 1-8.618-7.002l5.412 1.45a6.082 6.082 0 0 1 7.002-8.618l-1.45 5.412a6.082 6.082 0 0 1 8.618 7.002l-5.412-1.45a6.082 6.082 0 0 1-7.002 8.618l1.45-5.412Z"/><path d="M12 12v.01"/>',
  lightbulb: '<path d="M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5.7.7 1.3 1.5 1.5 2.5"/><path d="M9 18h6"/><path d="M10 22h4"/>',
  tv: '<rect width="20" height="15" x="2" y="7" rx="2" ry="2"/><polyline points="17 2 12 7 7 2"/>',
  refrigerator: '<path d="M5 6a4 4 0 0 1 4-4h6a4 4 0 0 1 4 4v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6Z"/><path d="M5 10h14"/><path d="M15 7v6"/>',
  "washing-machine": '<path d="M3 6h3"/><path d="M17 6h.01"/><rect width="18" height="20" x="3" y="2" rx="2"/><circle cx="12" cy="13" r="5"/><path d="M12 18a2.5 2.5 0 0 0 0-5 2.5 2.5 0 0 1 0-5"/>',
  "air-vent": '<path d="M6 12H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/><path d="M6 8h12"/><path d="M18.3 17.7a2.5 2.5 0 0 1-3.16 3.83 2.53 2.53 0 0 1-1.14-2V12"/><path d="M6.6 15.6A2 2 0 1 0 10 17v-5"/>',
  power: '<path d="M12 2v10"/><path d="M18.4 6.6a9 9 0 1 1-12.77.04"/>'
}

export default function (component) {
  const { data, key, parentElement, setStateValue } = component
  if (!data) return

  const mount = parentElement.querySelector(".sym-mount")
  if (!mount) return

  const safeId = String(key || "sym").replace(/[^a-zA-Z0-9_-]/g, "_")
  const filterId = `sym-goo-${safeId}`
  let card = mount.querySelector(".sym-card")

  if (!card) {
    mount.innerHTML = `
      <div class="sym-card" role="switch" tabindex="0" aria-checked="false">
        <div class="sym-left">
          <div class="sym-icon-box">
            <svg class="sym-icon-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"></svg>
          </div>
          <div class="sym-meta">
            <span class="sym-name"></span>
            <span class="sym-sub"></span>
          </div>
        </div>
        <div class="sym-switch">
          <div class="sym-track">
            <svg class="sym-goo-svg" width="62" height="32" viewBox="0 0 62 32" preserveAspectRatio="none">
              <defs>
                <filter id="${filterId}">
                  <feGaussianBlur in="SourceGraphic" stdDeviation="3.2" result="blur" />
                  <feColorMatrix in="blur" mode="matrix"
                    values="1 0 0 0 0  0 1 0 0 0  0 0 1 0 0  0 0 0 22 -9" result="goo" />
                  <feComposite in="SourceGraphic" in2="goo" operator="atop" />
                </filter>
              </defs>
              <g filter="url(#${filterId})">
                <circle class="sym-blob sym-blob-1" cx="13" cy="16" r="14" />
                <circle class="sym-blob sym-blob-2" cx="26" cy="16" r="14" />
                <circle class="sym-blob sym-blob-3" cx="38" cy="16" r="14" />
                <circle class="sym-blob sym-blob-4" cx="50" cy="16" r="14" />
              </g>
            </svg>
            <div class="sym-gloss"></div>
          </div>
          <div class="sym-drip"></div>
          <div class="sym-knob"></div>
        </div>
      </div>
    `
    card = mount.querySelector(".sym-card")
  }

  const iconSvg = card.querySelector(".sym-icon-svg")
  const nameEl = card.querySelector(".sym-name")
  const subEl = card.querySelector(".sym-sub")

  const isOn = Boolean(data.on)
  const isDark = Boolean(data.isDark)
  const watts = Number(data.watts ?? 0)
  const iconName = data.iconName || "power"

  card.dataset.icon = iconName
  if (iconSvg.dataset.icon !== iconName) {
    iconSvg.innerHTML = ICON_PATHS[iconName] || ICON_PATHS.power
    iconSvg.dataset.icon = iconName
  }
  nameEl.textContent = data.name || ""
  subEl.textContent = `${watts} W · ${isOn ? "ON" : "OFF"}`
  card.classList.toggle("is-on", isOn)
  card.classList.toggle("is-dark", isDark)
  card.setAttribute("aria-checked", String(isOn))

  const toggle = () => {
    const nextOn = !card.classList.contains("is-on")
    card.classList.toggle("is-on", nextOn)
    card.setAttribute("aria-checked", String(nextOn))
    subEl.textContent = `${watts} W · ${nextOn ? "ON" : "OFF"}`
    setStateValue("on", nextOn)
  }

  card.onclick = toggle
  card.onkeydown = (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault()
      toggle()
    }
  }
}
"""

_SYMBIOTE_TOGGLE = st.components.v2.component(
    "nilm_symbiote_toggle",
    html=_SYMBIOTE_HTML,
    css=_SYMBIOTE_CSS,
    js=_SYMBIOTE_JS,
)


def symbiote_appliance_toggle(
    *,
    name: str,
    watts: int,
    key: str,
    initial_on: bool = False,
) -> bool:
    component_state = st.session_state.get(key, {})
    is_on = bool(component_state.get("on", initial_on))
    icon_name = APPLIANCE_ICON_KEYS.get(name, "power")
    is_dark = getattr(st.context.theme, "type", "light") == "dark"

    result = _SYMBIOTE_TOGGLE(
        key=key,
        data={
            "name": name,
            "watts": watts,
            "iconName": icon_name,
            "on": is_on,
            "isDark": is_dark,
        },
        default={"on": is_on},
        on_on_change=lambda: None,
        width="stretch",
    )
    return bool(result.on)

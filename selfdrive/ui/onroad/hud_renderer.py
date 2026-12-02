import time
import pyray as rl
from dataclasses import dataclass
from opendbc.car.hyundai.values import CAR as HYUNDAI_CAR
from openpilot.common.constants import CV
from openpilot.selfdrive.ui.onroad.exp_button import ExpButton
from openpilot.selfdrive.ui.onroad.torque_tune_panel import TorqueTunePanel
from openpilot.system.ui.widgets.button import Button, ButtonStyle
from openpilot.selfdrive.ui.ui_state import ui_state, UIStatus
from openpilot.system.ui.lib.application import gui_app, FontWeight
from openpilot.system.ui.lib.multilang import tr
from openpilot.system.ui.lib.text_measure import measure_text_cached
from openpilot.system.ui.widgets import Widget

# Constants
SET_SPEED_NA = 255
KM_TO_MILE = 0.621371
CRUISE_DISABLED_CHAR = '–'
STALE_SECONDS_FULL_TRANSPARENT = 5.0
STOPPED_SPEED_THRESHOLD = 0.01


@dataclass(frozen=True)
class UIConfig:
  header_height: int = 430
  border_size: int = 30
  button_size: int = 192
  set_speed_width_metric: int = 200
  set_speed_width_imperial: int = 172
  set_speed_height: int = 204
  wheel_icon_size: int = 144
  freshness_marker_radius: int = 18
  freshness_marker_spacing: int = 150
  active_marker_ring_width: int = 5


@dataclass(frozen=True)
class FontSizes:
  current_speed: int = 176
  speed_unit: int = 66
  speed_source: int = 42
  gps_marker: int = 34
  max_speed: int = 40
  set_speed: int = 90


@dataclass(frozen=True)
class Colors:
  WHITE = rl.WHITE
  DISENGAGED = rl.Color(145, 155, 149, 255)
  OVERRIDE = rl.Color(145, 155, 149, 255)  # Added
  ENGAGED = rl.Color(128, 216, 166, 255)
  DISENGAGED_BG = rl.Color(0, 0, 0, 153)
  OVERRIDE_BG = rl.Color(145, 155, 149, 204)
  ENGAGED_BG = rl.Color(128, 216, 166, 204)
  GREY = rl.Color(166, 166, 166, 255)
  DARK_GREY = rl.Color(114, 114, 114, 255)
  BLACK_TRANSLUCENT = rl.Color(0, 0, 0, 166)
  WHITE_TRANSLUCENT = rl.Color(255, 255, 255, 200)
  BORDER_TRANSLUCENT = rl.Color(255, 255, 255, 75)
  HEADER_GRADIENT_START = rl.Color(0, 0, 0, 150)
  HEADER_GRADIENT_END = rl.BLANK
  FRESH_GREEN = rl.Color(40, 220, 80, 255)
  UNAVAILABLE = rl.Color(40, 220, 80, 0)


UI_CONFIG = UIConfig()
FONT_SIZES = FontSizes()
COLORS = Colors()


class HudRenderer(Widget):
  def __init__(self):
    super().__init__()
    """Initialize the HUD renderer."""
    self.is_cruise_set: bool = False
    self.is_cruise_available: bool = True
    self.set_speed: float = SET_SPEED_NA
    self.speed: float = 0.0
    self.speed_source: str = "ODOMETRY"
    self.active_marker: str = "ODO"
    self.v_ego_cluster_seen: bool = False
    self._button_diag_last_value = ui_state.params.get("CretaButtonDiagnostic")
    self._button_diag_button: str = ""
    self._button_diag_action: str = ""
    self._button_diag_until: float = 0.0

    self._font_semi_bold: rl.Font = gui_app.font(FontWeight.SEMI_BOLD)
    self._font_bold: rl.Font = gui_app.font(FontWeight.BOLD)
    self._font_medium: rl.Font = gui_app.font(FontWeight.MEDIUM)

    self._exp_button: ExpButton = ExpButton(UI_CONFIG.button_size, UI_CONFIG.wheel_icon_size)
    self._tune_panel = self._child(TorqueTunePanel())
    self._tune_button = self._child(Button("TUNE", self._open_tune_panel, font_size=32,
                                           button_style=ButtonStyle.TRANSPARENT_WHITE_BORDER, border_radius=10))

  @property
  def tune_panel_open(self) -> bool:
    return self._tune_panel.is_open

  def _open_tune_panel(self) -> None:
    if self._tune_panel.available():
      self._tune_panel.is_open = True

  @staticmethod
  def _service_age_seconds(sm, service: str) -> float | None:
    recv_frame = sm.recv_frame[service]
    if recv_frame <= 0 or recv_frame < ui_state.started_frame:
      return None
    return max(0, sm.frame - recv_frame) / max(gui_app.target_fps, 1)

  @staticmethod
  def _freshness_color(age_seconds: float | None) -> rl.Color:
    if age_seconds is None:
      return COLORS.UNAVAILABLE

    stale_fraction = min(max(age_seconds / STALE_SECONDS_FULL_TRANSPARENT, 0.0), 1.0)
    return rl.Color(
      COLORS.FRESH_GREEN.r,
      COLORS.FRESH_GREEN.g,
      COLORS.FRESH_GREEN.b,
      round(COLORS.FRESH_GREEN.a * (1.0 - stale_fraction)),
    )

  def _gps_service_has_fix(self, service: str) -> bool:
    sm = ui_state.sm
    return sm.alive[service] and sm.valid[service] and sm[service].hasFix

  def _set_active_speed_source(self, marker: str, source: str, v_ego: float) -> float:
    self.active_marker = marker
    self.speed_source = source
    return v_ego

  def _update_state(self) -> None:
    """Update HUD state based on car state and controls state."""
    sm = ui_state.sm
    if sm.recv_frame["carState"] < ui_state.started_frame:
      self.is_cruise_set = False
      self.set_speed = SET_SPEED_NA
      self.speed = 0.0
      self.speed_source = "ODOMETRY"
      self.active_marker = "ODO"
      return

    controls_state = sm['controlsState']
    car_state = sm['carState']
    self._observe_button_diagnostic()

    v_cruise_cluster = car_state.vCruiseCluster
    self.set_speed = (
      controls_state.vCruiseDEPRECATED if v_cruise_cluster == 0.0 else v_cruise_cluster
    )
    self.is_cruise_set = 0 < self.set_speed < SET_SPEED_NA
    self.is_cruise_available = self.set_speed != -1

    if self.is_cruise_set and not ui_state.is_metric:
      self.set_speed *= KM_TO_MILE

    v_ego_cluster = car_state.vEgoCluster
    self.v_ego_cluster_seen = self.v_ego_cluster_seen or v_ego_cluster != 0.0
    v_ego_odometry = v_ego_cluster if self.v_ego_cluster_seen else car_state.vEgo

    if abs(v_ego_odometry) <= STOPPED_SPEED_THRESHOLD:
      v_ego = self._set_active_speed_source("ODO", "ODOMETRY", 0.0)
    elif self._gps_service_has_fix("gpsLocationExternal"):
      v_ego = self._set_active_speed_source("EXT", "GPS EXT", sm["gpsLocationExternal"].speed)
    elif self._gps_service_has_fix("gpsLocation"):
      v_ego = self._set_active_speed_source("GPS", "GPS", sm["gpsLocation"].speed)
    else:
      v_ego = self._set_active_speed_source("ODO", "ODOMETRY", v_ego_odometry)

    speed_conversion = CV.MS_TO_KPH if ui_state.is_metric else CV.MS_TO_MPH
    self.speed = max(0.0, v_ego * speed_conversion)

  def _render(self, rect: rl.Rectangle) -> None:
    """Render HUD elements to the screen."""
    if self._tune_panel.is_open:
      self._tune_panel.render(rect)
      return
    # Draw the header background
    rl.draw_rectangle_gradient_v(
      int(rect.x),
      int(rect.y),
      int(rect.width),
      UI_CONFIG.header_height,
      COLORS.HEADER_GRADIENT_START,
      COLORS.HEADER_GRADIENT_END,
    )

    if self.is_cruise_available:
      self._draw_set_speed(rect)

    self._draw_current_speed(rect)
    self._draw_button_diagnostic(rect)

    button_x = rect.x + rect.width - UI_CONFIG.border_size - UI_CONFIG.button_size
    button_y = rect.y + UI_CONFIG.border_size
    self._exp_button.render(rl.Rectangle(button_x, button_y, UI_CONFIG.button_size, UI_CONFIG.button_size))
    if self._tune_panel.available():
      self._tune_button.render(rl.Rectangle(button_x - 185, button_y + 45, 150, 85))

  def user_interacting(self) -> bool:
    return self._tune_panel.is_open or self._exp_button.is_pressed or self._tune_button.is_pressed

  def _observe_button_diagnostic(self) -> None:
    # Read only the diagnostic param. The 100 Hz selfdrived path retains
    # button edges that a normal UI refresh could miss.
    cp = ui_state.CP
    if cp is None or cp.carFingerprint != HYUNDAI_CAR.HYUNDAI_CRETA_2ND_GEN:
      return
    raw = ui_state.params.get("CretaButtonDiagnostic")
    if raw is None or raw == self._button_diag_last_value:
      return
    self._button_diag_last_value = raw
    try:
      _, button, action = raw.decode("ascii").split(":")
    except (ValueError, UnicodeDecodeError):
      return
    if button in ("CRUISE", "LKAS") and action in ("PRESSED", "RELEASED"):
      self._button_diag_button = button
      self._button_diag_action = action
      self._button_diag_until = time.monotonic() + 2.0

  def _draw_button_diagnostic(self, rect: rl.Rectangle) -> None:
    if not self._button_diag_button or time.monotonic() > self._button_diag_until:
      return

    # Indicator below MAX speed; overlays never replace safety alerts.
    x, y = rect.x + 58, rect.y + 266
    w, h = 350, 96
    light = rl.Color(244, 244, 244, 255)
    active = rl.Color(128, 216, 166, 255) if self._button_diag_action == "PRESSED" else light
    rl.draw_rectangle_rounded(rl.Rectangle(x, y, w, h), 0.25, 8, rl.Color(0, 0, 0, 190))
    cx, cy = x + 54, y + 47

    if self._button_diag_button == "CRUISE":
      # Speedometer with pointer: the steering-wheel cruise main symbol.
      rl.draw_circle_lines(int(cx), int(cy), 27, active)
      rl.draw_line_ex(rl.Vector2(cx, cy), rl.Vector2(cx + 15, cy - 14), 5, active)
      rl.draw_circle(int(cx), int(cy), 4, active)
      label = "CRUISE MAIN"
    else:
      # Car between lane markings: the steering-wheel lane assist symbol.
      rl.draw_line_ex(rl.Vector2(cx - 29, cy - 28), rl.Vector2(cx - 29, cy + 28), 4, active)
      rl.draw_line_ex(rl.Vector2(cx + 29, cy - 28), rl.Vector2(cx + 29, cy + 28), 4, active)
      rl.draw_rectangle_rounded(rl.Rectangle(cx - 13, cy - 20, 26, 40), 0.20, 5, active)
      label = "LANE ASSIST"

    rl.draw_text_ex(self._font_semi_bold, label, rl.Vector2(x + 101, y + 10), 31, 0, light)
    rl.draw_text_ex(self._font_medium, self._button_diag_action, rl.Vector2(x + 101, y + 52), 28, 0, active)

  def _draw_set_speed(self, rect: rl.Rectangle) -> None:
    """Draw the MAX speed indicator box."""
    set_speed_width = UI_CONFIG.set_speed_width_metric if ui_state.is_metric else UI_CONFIG.set_speed_width_imperial
    x = rect.x + 60 + (UI_CONFIG.set_speed_width_imperial - set_speed_width) // 2
    y = rect.y + 45

    set_speed_rect = rl.Rectangle(x, y, set_speed_width, UI_CONFIG.set_speed_height)
    rl.draw_rectangle_rounded(set_speed_rect, 0.35, 10, COLORS.BLACK_TRANSLUCENT)
    rl.draw_rectangle_rounded_lines_ex(set_speed_rect, 0.35, 10, 6, COLORS.BORDER_TRANSLUCENT)

    max_color = COLORS.GREY
    set_speed_color = COLORS.DARK_GREY
    if self.is_cruise_set:
      set_speed_color = COLORS.WHITE
      if ui_state.status == UIStatus.ENGAGED:
        max_color = COLORS.ENGAGED
      elif ui_state.status == UIStatus.DISENGAGED:
        max_color = COLORS.DISENGAGED
      elif ui_state.status == UIStatus.OVERRIDE:
        max_color = COLORS.OVERRIDE

    max_text = tr("MAX")
    max_text_width = measure_text_cached(self._font_semi_bold, max_text, FONT_SIZES.max_speed).x
    rl.draw_text_ex(
      self._font_semi_bold,
      max_text,
      rl.Vector2(x + (set_speed_width - max_text_width) / 2, y + 27),
      FONT_SIZES.max_speed,
      0,
      max_color,
    )

    set_speed_text = CRUISE_DISABLED_CHAR if not self.is_cruise_set else str(round(self.set_speed))
    speed_text_width = measure_text_cached(self._font_bold, set_speed_text, FONT_SIZES.set_speed).x
    rl.draw_text_ex(
      self._font_bold,
      set_speed_text,
      rl.Vector2(x + (set_speed_width - speed_text_width) / 2, y + 77),
      FONT_SIZES.set_speed,
      0,
      set_speed_color,
    )

  def _draw_text_centered(self, rect: rl.Rectangle, text: str, y: float, font_size: int, color: rl.Color) -> None:
    text_size = measure_text_cached(self._font_medium, text, font_size)
    text_pos = rl.Vector2(rect.x + rect.width / 2 - text_size.x / 2, y - text_size.y / 2)
    rl.draw_text_ex(self._font_medium, text, text_pos, font_size, 0, color)

  def _draw_active_ring(self, center_x: float, center_y: float) -> None:
    for offset in range(UI_CONFIG.active_marker_ring_width):
      rl.draw_circle_lines(
        int(center_x),
        int(center_y),
        UI_CONFIG.freshness_marker_radius + 4 + offset,
        COLORS.WHITE,
      )

  def _draw_freshness_marker(self, center_x: float, center_y: float, label: str, service: str) -> None:
    sm = ui_state.sm
    color = self._freshness_color(self._service_age_seconds(sm, service))

    if color.a > 0:
      rl.draw_circle(int(center_x), int(center_y), UI_CONFIG.freshness_marker_radius, color)
      rl.draw_circle_lines(int(center_x), int(center_y), UI_CONFIG.freshness_marker_radius, COLORS.WHITE_TRANSLUCENT)

    if self.active_marker == label:
      self._draw_active_ring(center_x, center_y)

    label_size = measure_text_cached(self._font_medium, label, FONT_SIZES.gps_marker)
    label_pos = rl.Vector2(center_x - label_size.x / 2, center_y + UI_CONFIG.freshness_marker_radius + 10)
    label_color = COLORS.WHITE if self.active_marker == label else COLORS.WHITE_TRANSLUCENT
    rl.draw_text_ex(self._font_medium, label, label_pos, FONT_SIZES.gps_marker, 0, label_color)

  def _draw_freshness_markers(self, rect: rl.Rectangle) -> None:
    center_x = rect.x + rect.width / 2
    center_y = 385
    spacing = UI_CONFIG.freshness_marker_spacing

    self._draw_freshness_marker(center_x - spacing, center_y, "ODO", "carState")
    self._draw_freshness_marker(center_x, center_y, "GPS", "gpsLocation")
    self._draw_freshness_marker(center_x + spacing, center_y, "EXT", "gpsLocationExternal")

  def _draw_current_speed(self, rect: rl.Rectangle) -> None:
    """Draw the current vehicle speed and unit."""
    speed_text = str(round(self.speed))
    speed_text_size = measure_text_cached(self._font_bold, speed_text, FONT_SIZES.current_speed)
    speed_pos = rl.Vector2(rect.x + rect.width / 2 - speed_text_size.x / 2, 180 - speed_text_size.y / 2)
    rl.draw_text_ex(self._font_bold, speed_text, speed_pos, FONT_SIZES.current_speed, 0, COLORS.WHITE)

    unit_text = tr("km/h") if ui_state.is_metric else tr("mph")
    unit_text_size = measure_text_cached(self._font_medium, unit_text, FONT_SIZES.speed_unit)
    unit_pos = rl.Vector2(rect.x + rect.width / 2 - unit_text_size.x / 2, 290 - unit_text_size.y / 2)
    rl.draw_text_ex(self._font_medium, unit_text, unit_pos, FONT_SIZES.speed_unit, 0, COLORS.WHITE_TRANSLUCENT)

    self._draw_text_centered(rect, self.speed_source, 348, FONT_SIZES.speed_source, COLORS.WHITE_TRANSLUCENT)
    self._draw_freshness_markers(rect)

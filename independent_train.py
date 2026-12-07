# Standalone launcher for independent training careers.
# Usage:
#   py independent_train.py
#   py independent_train.py --card "Card Name" --agenda 3
#   py independent_train.py --card "Planned Perfection" --agenda 3 --debug 2 --save-images
#   py independent_train.py --card "Card Name" --agenda 3 --tt   (also runs auto_misc team trials each career, see screen 13)
#
# Portrait orientation only, designed for ADB (MumuPlayer), mirrors auto_misc.py's setup.
# Runs indefinitely, one full career cycle after another. Screen numbers refer
# to the screenshots in devtools/independent_flow; the whole loop lives in
# run_career_cycle():
#   1   home screen -> career button state (1B shows the Independent Training popup while a career is running/finished); leftover screens are walked home with one reactive template chain (popups answered with No first: a dialog titled "Confirm" only offers No/Yes), and unrecognized intro/notice screens are advanced with a safe-space tap:
#         Post-Career ribbon (training completed) -> popup -> Career button -> Complete Career screen -> finish the career,
#         Training Independently ribbon (training running) -> popup -> OCR timer -> wait at the popup until it shows 0:00:00 (interrupting popups are dismissed with their OK button; if the popup closes first, the overview/Complete Career screen is detected instead), Career button (no training) -> start a new career
#   2   scenario selection -> next
#   3   trainee selection -> next
#   4   legacy selection -> next
#   5   support formation (empty) -> friends card zone
#   6   borrow card popup -> card picked via OCR search (--card name, scroll + refresh until found) or the first card with the last login banner
#   7   support formation (filled) -> start career
#   8   final confirmation (initial) -> select independent training (if not selected) -> edit
#   9   agenda screen -> my agendas
#   10  my agendas -> load list slot 1/2/3 (--agenda)
#   11  agenda (filled): confirm the load (0, 1 or 2 popups: overwrite.png else close_btn.png), close the agenda screen
#   12  final confirmation (filled) -> hit Start the moment it is reachable
#   13  independent training: verify it actually began (the game can bounce back to the Support Formation screen right after Start!), then leave for the home screen via the Menu (13B: To Home) and wait at the Independent Training popup for the OCR timer to hit 0:00:00 (a popup that closes first is caught by polling the completion screens)
#       --tt option: right after reaching home and BEFORE the popup is opened, run "py auto_misc.py --tt" as a child process (team trials) and then restart the cycle, which walks back home and opens the popup as usual
#   14  overview screen -> OK
#   15  complete career screen -> spend all skill points (16-18: skill screen rounds, repeating while unspent points are detected): read SP counter (OCR), scan the whole list recording cost + gold flag + buy-list match, scroll back to top, then a two-tier greedy second pass: tier 1 buys every affordable skill from the stored buy list (config.json -> skill.skill_list), tier 2 maximizes the number of remaining skills bought (a gold skill's listed price includes the skill under it, which buying the gold auto-buys; if the base was picked as a cheaper single the plan upgrades it to the gold for the difference), the top of the list is reserved (pre-bought row 1 + 2 rows never bought)
#   18  complete career (all points spent) -> Complete Career button
#   19  complete career confirmation -> Finish
#   19.5 skill evolution (optional): select the first (evolve) radio of every skill, scrolling the list, then Confirm once enabled
#   20  career rank -> Next
#   21  sparks, umamusume details, rating, rewards and the event reward screens: reactive click chain (next / next2 / confirm / ok / retry / close, plus Cancel for the follow-trainer popup once past Finish) until to_home appears on the career complete screen
#       (28) -> loop back to screen 1
#
#   TODO for later:
#   - I want to save a screenshot of @devtools/independent_flow/21 - Sparks.jpg screen each run. It can be saved under log directory in a folder, last 20 screenshots are kept.
#   - Get matching algorithm from events.py and replace the existing one.
#   - assets/icons support_card_type'leri kullanarak sadece ilgili alanlari okuttur OCR'a sayfada
#   - device_action_wrapper'da drag'i kullan swipe'i degil
#   - locate_and_click - device_action_wrapper'den kullan
#   - get_secs'den sonra sleep'lere gerek yok
#   - skill_list_everything.json'da gene version olanlari alma - scrape_skilss.py ile ayiklanmis dosya yap
#   - auto misc - lr_match'i kullan step yerine
#   -  [INFO] Pressing Next (3). > [INFO] No more Next buttons visible, looking for to_home. /// It should click close instead

import argparse
import os
import re
import subprocess
import sys
import time

import cv2
import numpy as np
import Levenshtein

import pygetwindow as gw
import pyautogui
import keyboard

import utils.device_action_wrapper as device_action
import utils.constants as constants
import core.config as config
import core.bot as bot
from PIL import Image
from core.ocr import get_reader, extract_text, extract_number, extract_allowed_text
from core.recognizer import compare_brightness
from utils.screenshot import enhanced_screenshot, are_screenshots_same, enhance_image_for_ocr
import utils.adb_actions as adb_actions
from utils.adb_actions import init_adb
from adbutils import adb
from adbutils.errors import AdbError
from utils.log import info, warning, error, debug, args, init_logging
from utils.tools import sleep, get_secs
from rapidfuzz import fuzz
from core.events import find_best_match

config.reload_config()
init_logging()

if args.use_adb:
  bot.use_adb = True
  bot.device_id = args.use_adb
else:
  bot.use_adb = config.USE_ADB
  if config.DEVICE_ID and config.DEVICE_ID != "":
    bot.device_id = config.DEVICE_ID

init_adb()

bot.is_bot_running = True

stop_key = 'left ctrl+q'
def stop_callback():
  bot.is_bot_running = False
  print(f"{stop_key} pressed — stopping gracefully.")

# Register hotkey once
keyboard.add_hotkey(stop_key, stop_callback)

def focus_umamusume():
  if bot.use_adb:
    info("Using ADB no need to focus window.")
    constants.adjust_constants_x_coords(offset=-155)
    return True
  try:
    import pyautogui
    from utils.pyautogui_actions import screen_to_world_conversion_init
    win = gw.getWindowsWithTitle("Umamusume")
    target_window = next((w for w in win if w.title.strip() == "Umamusume"), None)
    if not target_window:
      info(f"Couldn't get the steam version window, trying {config.WINDOW_NAME}.")
      if not config.WINDOW_NAME:
        info("Window name cannot be empty! Please set window name in the config.")
        return False
      win = gw.getWindowsWithTitle(config.WINDOW_NAME)
      target_window = next((w for w in win if w.title.strip() == config.WINDOW_NAME), None)
      if not target_window:
        info(f"Couldn't find target window named \"{config.WINDOW_NAME}\". Please double check your window name config.")
        return False

      constants.adjust_constants_x_coords()
      if target_window.isMinimized:
        target_window.restore()
      else:
        target_window.minimize()
        sleep(0.2)
        target_window.restore()
        sleep(0.5)
      pyautogui.press("esc")
      pyautogui.press("f11")
      time.sleep(5)
      close_btn = pyautogui.locateCenterOnScreen("assets/buttons/bluestacks/close_btn.png", confidence=0.8, minSearchTime=2)
      if close_btn:
        pyautogui.click(close_btn)
      return True

    if target_window.width < 1920 or target_window.height < 1080:
      error(f"Your resolution is {target_window.width} x {target_window.height}. Minimum expected size is 1920 x 1080.")
      return
    if target_window.isMinimized:
      target_window.restore()
    else:
      target_window.minimize()
      sleep(0.2)
      target_window.restore()
      sleep(0.5)
    bot.windows_window = target_window
    if target_window.width > 1920 or target_window.height > 1080:
      info("Screen bigger than standard 1080p. Initializing screen space conversions.")
      screen_to_world_conversion_init()
  except Exception as e:
    error(f"Error focusing window: {e}")
    return False
  return True

def adb_alive():
  # Cheap liveness probe: is our serial still listed as a ready device?
  # adb.list() only queries the local ADB server (no device round-trip).
  if not bot.use_adb:
    return True
  try:
    return any(entry.serial == bot.device_id and entry.state == "device" for entry in adb.list())
  except Exception:
    return False

def recover_adb_connection(timeout_s=5 * 3):
  # The emulator can be closed/restarted mid-run: wait for its ADB serial to
  # come back, then rebind the module-level device handle. True when usable.
  deadline = time.time() + timeout_s
  attempts = 0
  while time.time() < deadline and bot.is_bot_running:
    attempts += 1
    try:
      adb.connect(bot.device_id, timeout=5)
    except Exception:
      pass
    if adb_alive():
      adb_actions.device = adb.device(bot.device_id)
      device_action.flush_screenshot_cache()
      info("ADB connection restored.")
      return True
    if attempts == 1 or attempts % 3 == 0:
      warning(f"ADB device {bot.device_id} is not available, retrying...")
    time.sleep(10)
  return False

# ---------------------------------------------------------------------------
# Launch parameters (own parser, doesn't interfere with utils.log's args)
# ---------------------------------------------------------------------------
launch_parser = argparse.ArgumentParser(add_help=False)
launch_parser.add_argument('--card', type=str, default=None,
  help='Support card name to select in the Friends card zone via OCR search. '
       'If omitted, the first card showing the last login banner is picked instead.')
launch_parser.add_argument('--agenda', type=int, choices=[1, 2, 3], default=1,
  help='Which "Load List" slot to use on the My Agendas screen. Defaults to 1.')
launch_parser.add_argument('--tt', action='store_true',
  help='After each training starts and the bot is back home, run "py auto_misc.py --tt" (team trials) and then restart the cycle.')
launch_args, _ = launch_parser.parse_known_args()

# ---------------------------------------------------------------------------
# Flow templates (portrait only)
# ---------------------------------------------------------------------------
flow_templates = {
  "career_btn": "assets/buttons/career_btn.png",
  "add_friends": "assets/buttons/add_friends.png",
  "last_login": "assets/buttons/last_login.png",
  "start_career_button": "assets/buttons/start_career_button.png",
  "independent_training_btn": "assets/buttons/independent_training_btn.png",
  "independent_training_active_btn": "assets/buttons/independent_training_active_btn.png",
  "edit_btn": "assets/buttons/edit_btn.png",
  "my_agendas": "assets/buttons/my_agendas.png",
  "load_list": "assets/buttons/load_list.png",
  "overwrite": "assets/buttons/overwrite.png",
  "start_btn": "assets/buttons/start_btn.png",
  "refresh_btn": "assets/buttons/tt_refresh_btn.png",
  "overview": "assets/ui/overview.png",
  "post_career": "assets/ui/post_career.png",
  "training_independently": "assets/ui/training_independently.png",
  "independent_training_banner": "assets/ui/independent_training_banner.png",
  "menu_btn": "assets/buttons/Menu_btn.png",
  "to_home_menu": "assets/buttons/to_home_menu.png",
  "complete_career_btn": "assets/buttons/complete_career_btn.png",
  "career_independent_btn": "assets/buttons/career_independent_btn.png",
  "independent_training_popup": "assets/ui/independent_training.png",
  "home_tab": "assets/buttons/main_menu_home.png",
  
}

dismiss_templates = {
  "no_btn": "assets/buttons/no_btn.png",
  "ok_btn": "assets/buttons/ok_btn.png",
  "ok_2_btn": "assets/buttons/ok_2_btn.png",
  "confirm_btn": "assets/buttons/confirm_btn.png",
  "close_btn": "assets/buttons/close_btn.png",
  "cancel_btn": "assets/buttons/cancel_btn.png",
}

# ---------------------------------------------------------------------------
# Regions / swipe coordinates.
# Computed at call time because adjust_constants_x_coords() shifts
# GAME_WINDOW_BBOX when running over ADB.
# ---------------------------------------------------------------------------
def game_window_ltrb():
  return constants.GAME_WINDOW_BBOX

MAX_CARD_CYCLES = 75          # refresh cycles before giving up on a card
MAX_ADVANCE_TAPS = 20         # safe-space taps allowed per blocked screen before giving up
TT_MISC_TIMEOUT_S = 10 * 60   # hard cap for the optional --tt auto_misc (team trials) run
CARD_NAME_MATCH_THRESHOLD = 0.75  # rapidfuzz ratio required to accept an OCR name match
# A dialog's green TITLE plate ("Confirm") uses the same art as confirm_btn.png,
# so the template also matches a few hundred pixels above the button row.
# Titles are drawn near the top of the portrait dialog; real buttons sit lower.
CONFIRM_TITLE_MAX_Y = 600
CARD_OCR_DEBUG_TOP_N = 20      # closest OCR readouts logged when a card name does not match

# Skill screen ("Learn") constants, measured on a 800x1080 portrait screenshot.
SKILL_SP_OFFSETS = (535, 332, -155, -698)  # SP counter, offsets relative to GAME_WINDOW_BBOX
BUY_ICON_THRESHOLD = 0.70      # buy_skill.png "+" buttons score ~0.74, not 0.9
GOLD_SAT_THRESHOLD = 40        # HSV saturation: gold card pixels ~77+, white ~15
GOLD_PIXEL_FRACTION = 0.5      # saturated-pixel share: gold rows 0.73-0.97, white 0.04-0.20
NAME_MATCH_THRESHOLD = 0.85    # Levenshtein ratio for skill name dedupe / target matching
SKILL_LIST_RESERVED_ROWS = 2   # costed rows at the top of the list, never bought (row 1 is pre-bought)

# Scrolling the skill list: rows sit ~157px apart, and a plain ADB swipe always
# flings (Unity keeps scrolling with momentum), so no_fling_swipe() holds the
# finger still before lifting. The step must keep every row's FIRST sighting
# mid-frame: with bigger steps rows appear only clipped at the frame edges,
# where the name OCR reads garbage and the gold strip falls outside the frame.
SKILL_SCROLL_STEP_PX = 420     # finger travel (safe, rows ~157px apart)
SKILL_SCROLL_DURATION_S = 0.5  # slow-swipe fallback only
NO_FLING_INTERP_POINTS = 10    # MOVE events interpolating the fast travel
NO_FLING_HOLD_EVENTS = 40      # stationary MOVE events before the lift
NO_FLING_SUPPORTED = True      # flips off after the first "input motionevent" failure

# Skill Evolution screen (appears between the Complete Career confirmation and
# the career rank screen when the trainee has evolvable skills). Every skill
# shows two radio buttons: the evolve option on top (coloured card) and "Don't
# evolve" below (white card). Select the first radio of each pair, scrolling for
# long lists; Confirm turns bright green once every skill has a choice.
EVOLUTION_RADIO_THRESHOLD = 0.80   # radio_btn matches ~0.9
EVOLUTION_PAIR_MAX_GAP = 150       # the two radios of one skill sit ~113px apart
EVOLUTION_CARD_MIN_SAT = 35        # evolve cards ~76 mean saturation, Don't evolve ~6
EVOLUTION_CONFIRM_MIN_VALUE = 170  # enabled Confirm ~207 brightness, disabled ~131
EVOLUTION_SCROLL_STEP_PX = 300
EVOLUTION_MAX_SCROLLS = 8

def skill_sp_region():
  return constants.add_tuple_elements(game_window_ltrb(), SKILL_SP_OFFSETS)

def skill_scroll_step_end():
  # End point of one predictable scroll step, starting from SKILL_SCROLL_BOTTOM_MOUSE_POS.
  x, y = constants.SKILL_SCROLL_BOTTOM_MOUSE_POS
  return (x, y - SKILL_SCROLL_STEP_PX)

def no_fling_swipe(start_xy, end_xy):
  # Scroll gesture: press, travel fast, hold still, then lift. The hold kills fling momentum, so the list moves exactly the dragged distance. Falls back to a slow plain swipe when the device doesn't support 'input motionevent'.
  global NO_FLING_SUPPORTED
  if bot.use_adb and adb_actions.device is not None and NO_FLING_SUPPORTED:
    x1, y1 = start_xy
    x2, y2 = end_xy
    parts = [f"input motionevent DOWN {x1} {y1}"]
    for i in range(1, NO_FLING_INTERP_POINTS + 1):
      parts.append(f"input motionevent MOVE {x1 + (x2 - x1) * i // NO_FLING_INTERP_POINTS} {y1 + (y2 - y1) * i // NO_FLING_INTERP_POINTS}")
    for _ in range(NO_FLING_HOLD_EVENTS):
      parts.append(f"input motionevent MOVE {x2} {y2}")
    parts.append(f"input motionevent UP {x2} {y2}")
    output = str(adb_actions.device.shell(";".join(parts)) or "")
    if "Exception" in output:
      warning("input motionevent is not supported by this device, falling back to slow swipes.")
      adb_actions.device.shell(f"input motionevent UP {x2} {y2}")  # release a half-injected gesture, best effort
      NO_FLING_SUPPORTED = False
    return
  device_action.swipe(start_xy, end_xy, duration=SKILL_SCROLL_DURATION_S)

def skill_frames_equal(screenshot1, screenshot2):
  # Compare two skill-screen frames, excluding the right edge: the scrollbar fades in and out after every scroll and would keep comparisons failing.
  return are_screenshots_same(screenshot1[:, 100:650], screenshot2[:, 100:650], diff_threshold=5)

def settle_skill_scroll(max_wait_s=3.5):
  # Wait until the skill list stops moving (also covers the screen's entrance animation, so scanning never happens on a moving frame), then return the settled screenshot.
  time.sleep(0.4)
  device_action.flush_screenshot_cache()
  screenshot = device_action.screenshot(region_ltrb=constants.SCROLLING_SKILL_SCREEN_BBOX)
  deadline = time.time() + max_wait_s
  while time.time() < deadline:
    time.sleep(0.4)
    device_action.flush_screenshot_cache()
    screenshot2 = device_action.screenshot(region_ltrb=constants.SCROLLING_SKILL_SCREEN_BBOX)
    if skill_frames_equal(screenshot, screenshot2):
      return screenshot2
    screenshot = screenshot2
  debug("Skill list did not fully settle in time, using the latest frame.")
  return screenshot

# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------
def dismiss_popups(max_rounds=3):
  # Dismiss unexpected popups, No first (a dialog titled "Confirm" is answered
  # with its No button), then ok / confirm / close / cancel. Returns True if
  # any were clicked.
  any_clicked = False
  for _ in range(max_rounds):
    device_action.flush_screenshot_cache()
    screenshot = device_action.screenshot()
    matches = device_action.multi_match_templates(dismiss_templates, screenshot=screenshot)
    # The dialog title shares confirm_btn's art; only the button row is real.
    if matches.get("confirm_btn"):
      matches["confirm_btn"] = [box for box in matches["confirm_btn"] if box[1] >= CONFIRM_TITLE_MAX_Y]
    clicked = False
    for name in ["no_btn", "ok_btn", "ok_2_btn", "confirm_btn", "close_btn", "cancel_btn"]:
      boxes = matches.get(name)
      if boxes:
        x, y, w, h = boxes[0]
        offset_x = constants.GAME_WINDOW_REGION[0]
        device_action.click(target=(offset_x + x + w // 2, y + h // 2), text=f"Dismissed popup with {name}.")
        clicked = True
        any_clicked = True
        sleep(0.8)
        break
    if not clicked:
      break
  return any_clicked

def tap_to_advance():
  # Universal "next" for story/dialogue/notice screens that have no template:
  # the game advances them on any tap, so tap the main bot's safe space
  # (top-center, deliberately clear of buttons). Only call this once the known
  # navigation buttons and popups have all been ruled out, and cap the
  # caller's own tap count.
  if not bot.is_bot_running:
    return False
  device_action.click(target=constants.SAFE_SPACE_MOUSE_POS)
  debug("Tapped the safe space to advance an unrecognized screen.")
  return True

def wait_for_and_click(img_path, timeout_s=20, region_ltrb=None, settle=0.5):
  deadline = time.time() + timeout_s
  while time.time() < deadline:
    device_action.flush_screenshot_cache()
    if device_action.locate_and_click(img_path, min_search_time=get_secs(0.5), region_ltrb=region_ltrb or game_window_ltrb()):
      sleep(settle)
      return True
    sleep(0.5)
  error(f"Could not find \"{img_path}\" within {timeout_s} seconds.")
  return False

def click_back_btn():
  # Click the bottom-screen back button (exits the skill screen).
  return device_action.locate_and_click("assets/buttons/back_btn.png", min_search_time=get_secs(3), region_ltrb=constants.SCREEN_BOTTOM_BBOX)

# ---------------------------------------------------------------------------
# Card selection helpers
# ---------------------------------------------------------------------------
def normalize_name(text):
  return " ".join(re.sub(r"[^a-z0-9 ]", " ", text.lower()).split())

# The game wraps card names in brackets, but the OCR allowlist has no bracket
# glyphs, so they get misread as these lookalike characters glued to the
# name's ends ("[Planned Perfection]" reads as "IPlanned Perfectionl").
BRACKET_ARTIFACTS = "[]|!Il1"

def strip_bracket_artifacts(text):
  # Strip the brackets' misread lookalikes from an OCR'd card name's ends (boundary-only: the same characters inside the name are legitimate).
  return text.strip().strip(BRACKET_ARTIFACTS)

def ocr_find_card(screenshot_img, card_name):
  # OCR the card list, return (x, y, matched_text, score) of the best name match or None. Coordinates are relative to the passed screenshot.
  icon_matches = device_action.multi_match_templates(constants.SUPPORT_ICONS, screenshot_img, threshold=0.8, template_scaling=0.88)
  all_matches = []
  for match_category in icon_matches.values():
    for match in match_category:
      all_matches.append(match)
  results = []
  for match in all_matches:
    match_dict = {
      "match":match,
      "card_name":"",
      #for now we don't need support_name but it could be useful later. DO NOT DELETE
      "support_name":""
    }
    cut_screenshot = device_action.screenshot(region_xywh=(match[0]+35, match[1]+35, 430, 25))
    cut_screenshot = enhance_image_for_ocr(cut_screenshot, resize_factor=3, binarize_threshold=None)
    match_dict["card_name"]=extract_text(cut_screenshot)

    #for now we don't need support_name but it could be useful later. DO NOT DELETE
    #cut_screenshot = device_action.screenshot(region_xywh=(match[0]+35, match[1]+60, 430, 25))
    #cut_screenshot = enhance_image_for_ocr(cut_screenshot, resize_factor=3, binarize_threshold=None)
    #match_dict["support_name"]=extract_text(cut_screenshot)
    results.append(match_dict)
  
  sorted_texts = [{"event_name": item["card_name"]} for item in results]
  result = find_best_match(card_name, sorted_texts)
  if result[1] <= CARD_NAME_MATCH_THRESHOLD:
    #return none here because of dumbass AI code
    return None
  for item in results:
    if result[0] == item["card_name"]:
      return (item["match"][0], item["match"][1]), result[0], result[1]
  #should not happen
  return None

def card_list_page_changed(before, after):
  if before is None or after is None or before.shape != after.shape:
    return False
  return float(np.mean(cv2.absdiff(before, after))) > 2.0

def scroll_card_list():
  # Swipe the card list up one page. Returns True if the visible content changed.
  device_action.flush_screenshot_cache()
  before = device_action.screenshot()
  x, y = game_window_ltrb()[0], game_window_ltrb()[1]
  #shortened distance because some cards were halfway through the text on the bottom of the screen
  #then at the end of swipe they were halfway through the text on the top of the screen
  device_action.swipe((x + 400, y + 820), (x + 400, y + 470), duration=0.4)
  #0.6 is not enough time for the swipe action's inertia to finish, so making this 1
  sleep(1)
  device_action.flush_screenshot_cache()
  after = device_action.screenshot()
  return card_list_page_changed(before, after)

def refresh_card_list():
  info("Reached the end of the card list, hitting the refresh button and starting over.")
  if not device_action.locate_and_click(flow_templates["refresh_btn"], min_search_time=get_secs(2), region_ltrb=game_window_ltrb()):
    warning("Refresh button not found, continuing anyway.")
  sleep(1)

def scan_card_list(find_and_click, label, max_cycles=MAX_CARD_CYCLES):
  # Scroll/scan the card list, calling find_and_click(screenshot) each cycle until it returns True (a card was clicked).
  for cycle in range(1, max_cycles + 1):
    device_action.flush_screenshot_cache()
    if find_and_click(device_action.screenshot()):
      return True
    info(f"{label} not visible (cycle {cycle}/{max_cycles}). Scanning further.")
    if not scroll_card_list():
      refresh_card_list()
  error(f"Could not find {label} after {max_cycles} scroll/refresh cycles.")
  return False

def select_card_by_ocr(card_name, max_cycles=MAX_CARD_CYCLES):
  # Click the card matching card_name via OCR search.
  def find_and_click(screenshot):
    hit = ocr_find_card(screenshot, card_name)
    if not hit:
      return False
    (x, y), text, score = hit
    info(f"Found card \"{text}\" (match score {score:.2f}). Clicking it.")
    device_action.click(target=(constants.GAME_WINDOW_REGION[0] + x, y))
    sleep(0.5)
    return True
  return scan_card_list(find_and_click, f"card \"{card_name}\"", max_cycles)

def select_first_last_login_card(max_cycles=MAX_CARD_CYCLES):
  # Click the first card showing the last login banner.
  def find_and_click(screenshot):
    if not device_action.locate_and_click(flow_templates["last_login"], min_search_time=get_secs(0.5), region_ltrb=game_window_ltrb()):
      return False
    info("Selected the first card with the last login banner.")
    sleep(0.5)
    return True
  return scan_card_list(find_and_click, "a card with the last login banner", max_cycles)

# ---------------------------------------------------------------------------
# Skill screen helpers (cost-aware skill buying)
# ---------------------------------------------------------------------------
def read_skill_points():
  # OCR the Skill Points counter on the Learn screen. Returns -1 on failure.
  img = device_action.screenshot(region_ltrb=skill_sp_region())
  value = extract_number(Image.fromarray(img))
  debug(f"Skill points OCR read: {value}")
  return value

def ocr_row_name(world_icon):
  # OCR the skill name of a row, given the row's buy button in world coords.
  x, y, _, _ = world_icon
  return extract_text(enhanced_screenshot((x - 505, y - 48, 390, 26)))

def ocr_row_cost(world_icon):
  # OCR the skill cost of a row, given the row's buy button in world coords.
  x, y, _, _ = world_icon
  return extract_number(enhanced_screenshot((x - 75, y - 5, 70, 40)))

def is_gold_row(region_screenshot, icon):
  # Gold skills use a saturated card, normal ones near-grayscale. Samples the card area left of the buy button, clipped to the frame so partially visible rows still classify. True/False, or None when too little area is visible.
  rx, ry, _, _ = icon
  height = region_screenshot.shape[0]
  y1, y2 = max(0, ry - 20), min(height, ry + 80)
  x1, x2 = rx - 70, rx - 5
  if y2 - y1 < 40 or x2 <= x1:
    return None
  box = region_screenshot[y1:y2, x1:x2]
  saturation = cv2.cvtColor(box, cv2.COLOR_RGB2HSV)[:, :, 1]
  gold_fraction = float(np.mean(saturation > GOLD_SAT_THRESHOLD))
  return gold_fraction > GOLD_PIXEL_FRACTION

def find_name_match(text, candidates, threshold=NAME_MATCH_THRESHOLD):
  # Fuzzy-match an OCR'd skill name against candidate names. Returns (best, score).
  best, best_score = None, 0.0
  for candidate in candidates:
    score = Levenshtein.ratio(normalize_name(text), normalize_name(candidate))
    if score > best_score:
      best_score, best = score, candidate
  if best_score >= threshold:
    return best, best_score
  return None, best_score

def is_wanted_skill(name):
  # True when an OCR'd skill name matches the main bot's stored buy list
  # (config.json -> skill.skill_list, already loaded by reload_config()).
  skill_list = getattr(config, "SKILL_LIST", None) or []
  return find_name_match(name, skill_list)[0] is not None

def match_skill_icons(screenshot_region):
  # Match buy buttons on a SCROLLING_SKILL_SCREEN_BBOX screenshot, sorted top to bottom.
  icons = device_action.match_template("assets/icons/buy_skill.png", screenshot_region, threshold=BUY_ICON_THRESHOLD)
  icons.sort(key=lambda box: box[1])
  return icons

def scan_skill_list(max_pages=40):
  # First pass: scroll the whole skill list, recording name, cost and gold flag per row. Returns (entries, pages).
  entries = []
  pages = 0
  x1, y1, _, _ = constants.SCROLLING_SKILL_SCREEN_BBOX
  screenshot1 = settle_skill_scroll()
  while pages < max_pages:
    region_height = screenshot1.shape[0]
    for icon in match_skill_icons(screenshot1):
      # Clipped rows must not be recorded: their name OCRs garbage and
      # re-sightings could overwrite a good cost with a misread one. Every
      # row gets a mid-frame sighting on another page (see SKILL_SCROLL_STEP_PX).
      if icon[1] < 48 or icon[1] > region_height - 40:
        debug(f"Skill row skipped, clipped at the frame edge (icon y {icon[1]}).")
        continue
      world_icon = (icon[0] + x1, icon[1] + y1, icon[2], icon[3])
      name = ocr_row_name(world_icon)
      cost = ocr_row_cost(world_icon)
      gold = is_gold_row(screenshot1, icon)
      if not name or cost <= 0:
        debug(f"Skill row skipped, unreadable name/cost: \"{name}\", {cost}.")
        continue
      existing, _ = find_name_match(name, [entry["name"] for entry in entries])
      if existing:
        # Seen on an overlapping scroll frame; refresh with the better sighting.
        for entry in entries:
          if entry["name"] == existing:
            entry["cost"] = cost
            if gold is not None and gold != entry["gold"]:
              debug(f"Skill \"{existing}\" gold flag changed to {gold} on a re-sighting.")
              entry["gold"] = gold
            break
        continue
      wanted = is_wanted_skill(name)
      entries.append({"name": name, "cost": cost, "gold": bool(gold), "wanted": wanted})
      info(f"Skill found: \"{name}\", cost {cost}, {'gold' if gold else 'normal'}{' (on the buy list)' if wanted else ''}.")
    no_fling_swipe(constants.SKILL_SCROLL_BOTTOM_MOUSE_POS, skill_scroll_step_end())
    pages += 1
    screenshot2 = settle_skill_scroll()
    if skill_frames_equal(screenshot1, screenshot2):
      debug("Reached the end of the skill list.")
      break
    screenshot1 = screenshot2
  # The scan starts at the top of the list and rows are recorded in list
  # order (monotonic scroll, top-to-bottom within each frame), so the first
  # recorded entries are the reserved rows at the top. The disabled row 1 is
  # already excluded above by the cost <= 0 check.
  for entry in entries[:SKILL_LIST_RESERVED_ROWS]:
    info(f"Ignoring legacy skills \"{entry['name']}\".")
  entries = entries[SKILL_LIST_RESERVED_ROWS:]
  return entries, pages

def reopen_skill_screen(pages=0):
  # Back out and reopen the skill screen (much faster than scrolling back up); falls back to scrolling to the top. True when the skill screen is open.
  click_back_btn()
  sleep(get_secs(1))
  if device_action.locate_and_click("assets/buttons/complete_career_skills_btn.png", min_search_time=get_secs(5)):
    sleep(get_secs(1))
    debug("Skill screen reopened, list back at the top.")
    return True
  warning("Could not reopen the skill screen, scrolling back to the top instead.")
  for _ in range(pages + 2):
    screenshot1 = settle_skill_scroll()
    no_fling_swipe(constants.SKILL_SCROLL_TOP_MOUSE_POS, constants.SKILL_SCROLL_BOTTOM_MOUSE_POS)
    screenshot2 = settle_skill_scroll()
    if skill_frames_equal(screenshot1, screenshot2):
      debug("Scrolled back to the top of the skill list.")
      return True
  return False

def plan_purchases(entries, skill_points):
  # Two-tier greedy plan, final; executed as-is by the second pass. Tier 1:
  # skills on the stored buy list (config.SKILL_LIST) are planned first —
  # they outrank count-maximization. Tier 2: everything else, cheapest first
  # to maximize the number of skills bought with the remaining SP. A gold
  # skill auto-buys the row under it and its price already includes that
  # row: the bundle covers both. A base picked earlier as a cheaper single
  # is upgraded to the bundle for the difference (the game charges
  # gold - base), instead of double-buying.
  items = []
  for index, entry in enumerate(entries):
    items.append({"names": [entry["name"]], "cost": entry["cost"],
                  "gold": entry["gold"], "wanted": entry.get("wanted", False), "successor": None})
    if entry["gold"] and index + 1 < len(entries):
      successor = entries[index + 1]
      if successor["cost"] >= entry["cost"]:
        # The row under a gold is always its cheaper base skill; anything
        # else is an OCR glitch, keep the gold a full-price single.
        continue
      items.append({"names": [entry["name"], successor["name"]], "cost": entry["cost"],
                    "gold": True, "wanted": entry.get("wanted", False), "successor": successor["name"]})
  # Buy-list tier first, then cheapest first (maximizes the purchase count);
  # bundles beat equally-priced singles so a gold is preferred over buying
  # gold + base separately.
  items.sort(key=lambda item: (0 if item["wanted"] else 1, item["cost"], 0 if item["successor"] else 1))
  remaining = skill_points
  picks = []
  bought = set()
  for item in items:
    if item["names"][0] in bought:
      # Already acquired (e.g. a gold bundle's successor picked earlier).
      continue
    if item["successor"] and item["successor"] in bought:
      # Upgrade the earlier cheap single to the bundle (pay the difference).
      single = next((p for p in picks if p["successor"] is None and p["names"][0] == item["successor"]), None)
      if single is None or item["cost"] - single["cost"] > remaining:
        continue
      picks.remove(single)
      remaining -= item["cost"] - single["cost"]
      picks.append(item)
      for name in item["names"]:
        bought.add(name)
      info(f"Plan upgrades \"{item['successor']}\" to the gold bundle \"{item['names'][0]}\" "
           f"for {item['cost'] - single['cost']} extra SP.")
      continue
    if item["cost"] > remaining:
      continue
    picks.append(item)
    remaining -= item["cost"]
    for name in item["names"]:
      bought.add(name)
  spent = skill_points - remaining
  wanted_count = sum(len(item["names"]) for item in picks if item["wanted"])
  info(f"Purchase plan: {sum(len(item['names']) for item in picks)} skills ({wanted_count} from the buy list) "
       f"for {spent} SP, {remaining} SP left over.")
  for item in picks:
    chain = " (gold skill; base auto-bought)" if item["successor"] else ""
    info(f"  Plan: {', '.join(item['names'])} for {item['cost']} SP{chain}.")
  return picks

def execute_purchases(picks, pages, buy_everything=False, first_only=False):
  # Second pass: scroll the list and click the planned skills' buy buttons. With buy_everything=True (SP OCR failed or later rounds), every active buy button is clicked; with first_only=True, stop after the first purchase. Returns how many buttons were clicked.
  picked_names = []
  target_gold = {}
  if picks is not None:
    for item in picks:
      key = normalize_name(item["names"][0])
      picked_names.append(key)
      target_gold[key] = item["gold"]
  clicked = set()
  bought_count = 0
  reserved_left = SKILL_LIST_RESERVED_ROWS  # costed rows at the top of the list, never bought
  x1, y1, _, _ = constants.SCROLLING_SKILL_SCREEN_BBOX
  screenshot1 = settle_skill_scroll()
  for _ in range(pages + 2):
    for icon in match_skill_icons(screenshot1):
      world_icon = (icon[0] + x1, icon[1] + y1, icon[2], icon[3])
      name = ocr_row_name(world_icon)
      if not name:
        continue
      if buy_everything:
        cost = ocr_row_cost(world_icon)
        if cost <= 0:
          debug(f"Skill \"{name}\" has no SP cost (pre-bought or disabled), skipping.")
          continue
        if reserved_left > 0:
          reserved_left -= 1
          info(f"Ignoring reserved skill \"{name}\" (Skipping legacy skills).")
          continue
        match = name
      else:
        match, _ = find_name_match(name, picked_names)
      if not match or match in clicked:
        continue
      button_shot = device_action.screenshot(region_xywh=world_icon)
      if not compare_brightness("assets/icons/buy_skill.png", button_shot, brightness_diff_threshold=0.20):
        info(f"\"{name}\" is not affordable anymore, skipping.")
        continue
      if not buy_everything and target_gold.get(match):
        info(f"Buying \"{name}\" (Gold skill).")
      else:
        info(f"Buying \"{name}\".")
      device_action.click(target=(world_icon[0] + 5, world_icon[1] + 5), duration=0.15)
      clicked.add(match)
      bought_count += 1
      if first_only:
        return bought_count
    no_fling_swipe(constants.SKILL_SCROLL_BOTTOM_MOUSE_POS, skill_scroll_step_end())
    screenshot2 = settle_skill_scroll()
    if skill_frames_equal(screenshot1, screenshot2):
      break
    screenshot1 = screenshot2
  return bought_count

def confirm_skill_purchases():
  # Apply the picked skills and leave the skill screen (same exit as core.skill.buy_skill).
  device_action.locate_and_click("assets/buttons/confirm_btn.png", min_search_time=get_secs(3))
  sleep(0.5)
  device_action.locate_and_click("assets/buttons/learn_btn.png", min_search_time=get_secs(3))
  sleep(0.5)
  device_action.locate_and_click("assets/buttons/close_btn.png", min_search_time=get_secs(4))
  click_back_btn()

def buy_skills_cost_aware(max_pages=40):
  # Read SP, scan the list, plan a cost-aware greedy purchase, execute it, confirm. Falls back to clicking every affordable skill when the SP counter can't be read.
  sleep(get_secs(1))
  skill_points = read_skill_points()
  if skill_points < 0:
    warning("Could not read the skill points counter, falling back to buying every affordable skill.")
    bought_count = execute_purchases(None, max_pages, buy_everything=True)
    info(f"Bought {bought_count} skills. Confirming purchase.")
    confirm_skill_purchases()
    return
  info(f"Skill points available: {skill_points}.")
  entries, pages = scan_skill_list(max_pages)
  if not entries:
    warning("No buyable skills found on the skill screen, leaving it.")
    click_back_btn()
    return
  if not reopen_skill_screen(pages):
    warning("Skill list may not be at the top, some planned skills can be missed.")
  picks = plan_purchases(entries, skill_points)
  if picks:
    bought_count = execute_purchases(picks, pages)
    remaining_sp = read_skill_points()
    info(f"Bought {bought_count} skills, skill points now {remaining_sp}. Confirming purchase.")
    confirm_skill_purchases()
  else:
    info("Nothing affordable to buy, leaving the skill screen.")
    click_back_btn()

# ---------------------------------------------------------------------------
# Post-training steps
# ---------------------------------------------------------------------------
# ANSI colors (work in modern Windows terminals).
PROGRESS_WHITE, PROGRESS_YELLOW, PROGRESS_GREEN, PROGRESS_RESET = "\x1b[37m", "\x1b[33m", "\x1b[32m", "\x1b[0m"
PROGRESS_BAR_WIDTH = 30
PROGRESS_HEADER = "Independent training in progress."

def print_progress(slept, total_seconds):
  # Render one frame of the color-coded countdown display: centered percent
  # label inside the bar, minutes left color-coded (green <= 10, yellow
  # <= 25, white above). Call on every minute change.
  minutes_left = (total_seconds - slept) // 60
  color = PROGRESS_GREEN if minutes_left <= 10 else (PROGRESS_YELLOW if minutes_left <= 25 else PROGRESS_WHITE)
  percent = slept * 100 // total_seconds
  filled = PROGRESS_BAR_WIDTH * percent // 100
  # Block characters need a UTF-8 capable stdout (interactive console); fall
  # back to ASCII when the output is redirected to a non-UTF-8 stream.
  fill_char, empty_char = ("█", "░") if "utf" in (sys.stdout.encoding or "").lower() else ("#", "-")
  label = f" {percent}% "
  label_pos = (PROGRESS_BAR_WIDTH - len(label)) // 2
  bar = "".join(
    label[i - label_pos] if label_pos <= i < label_pos + len(label)
    else (fill_char if i < filled else empty_char)
    for i in range(PROGRESS_BAR_WIDTH)
  )
  os.system("cls" if os.name == "nt" else "clear")
  print(f"{PROGRESS_RESET}{PROGRESS_HEADER}{PROGRESS_RESET}")
  print(f"")
  print(f"Time Left: {color}{minutes_left:02d} Minutes{PROGRESS_RESET}")
  print(f"{PROGRESS_RESET}{bar}{PROGRESS_RESET}")

# ---------------------------------------------------------------------------
# Independent Training popup (OCR timer wait)
# ---------------------------------------------------------------------------
# The popup is located via its green header banner; the "Time Left" text sits
# at a fixed offset from it (offsets measured on the popup screenshot: reads
# "0:37:57 left", region x 480-645, y 578-622 for a banner at (402, 347)).
POPUP_TIMER_OFFSETS = (78, 231, 243, 275)

def read_popup_time_left():
  # OCR the "Time Left" timer on the main-menu Independent Training popup. The
  # popup may be unreadable while it is transitioning/loading, so retry every
  # second for up to 15 seconds. Returns seconds left, or None when unreadable.
  deadline = time.time() + 15
  while True:
    banner = device_action.locate(flow_templates["independent_training_popup"], min_search_time=0)
    if banner:
      cx, cy = banner
      x1, y1, x2, y2 = POPUP_TIMER_OFFSETS
      device_action.flush_screenshot_cache()
      img = device_action.screenshot(region_ltrb=(cx + x1, cy + y1, cx + x2, cy + y2))
      text = extract_allowed_text(Image.fromarray(img), allowlist="0123456789:")
      match = re.search(r"(\d+):(\d+):(\d+)", text)
      if match:
        h, m, s = (int(part) for part in match.groups())
        return h * 3600 + m * 60 + s
      debug(f"Popup timer OCR read: {text!r}")
    if time.time() >= deadline or not bot.is_bot_running:
      return None
    time.sleep(1)

def dismiss_popup_ok():
  # Dismiss a system popup covering the training popup with its OK button
  # (ok_2_btn first, then ok_btn). Only OK buttons are pressed on purpose:
  # the training popup itself has a Cancel button that must never be clicked
  # here, and generic dismiss_popups() would also click it.
  for name in ("ok_2_btn", "ok_btn"):
    if device_action.locate_and_click(dismiss_templates[name], min_search_time=get_secs(1), region_ltrb=game_window_ltrb()):
      info(f"Dismissed an interrupting popup with {name}.")
      sleep(get_secs(1))
      return True
  return False

def poll_training_completion_state(timeout_s=60):
  # The popup can close as the timer hits zero, before the confirm OCR read.
  # Poll the screens that follow a finished training for a short grace period
  # so the wait does not abort mid-transition. Returns "overview", "complete",
  # "post_career", "home" or None.
  deadline = time.time() + timeout_s
  while time.time() < deadline:
    if not bot.is_bot_running:
      return None
    device_action.flush_screenshot_cache()
    if device_action.locate(flow_templates["independent_training_popup"], min_search_time=0):
      # Still open: the screens behind it are not actionable, so this is not
      # the popup-closed case (the caller retries or fails as before).
      return None
    if device_action.locate(flow_templates["overview"], min_search_time=0):
      info("Training overview screen detected after the popup closed.")
      return "overview"
    if device_action.locate(flow_templates["complete_career_btn"], min_search_time=0):
      info("Complete Career screen detected after the popup closed.")
      return "complete"
    state = detect_career_state(min_search=0)
    if state == "post_career":
      info("Home screen with the Post-Career ribbon detected after the popup closed.")
      return "post_career"
    if state == "career_btn":
      info("Home screen detected with no career running after the popup closed.")
      return "home"
    sleep(1)
  return None

def wait_independent_training_popup(max_wait_s=50 * 60):
  # Wait at the main-menu Independent Training popup until the training ends:
  # OCR the time left, sleep the countdown in real time (never past max_wait_s),
  # then confirm "0:00:00" with a second read. An interrupting popup that
  # covers the timer is dismissed with its OK button and the read retried; a
  # mismatched confirm loops into a fresh read. Returns "zero" when the timer
  # confirmed zero, the completion state when the popup closed first
  # ("overview", "complete", "post_career", "home"), or None on failure.
  deadline = time.time() + max_wait_s
  while time.time() < deadline:
    if not bot.is_bot_running:
      return None
    seconds_left = read_popup_time_left()
    if not bot.is_bot_running:
      return None
    if seconds_left is None:
      if dismiss_popup_ok():
        continue
      if device_action.locate(flow_templates["independent_training_popup"], min_search_time=0):
        warning("Could not read the time left on the Independent Training popup.")
        return None
      # The popup is gone: the training may have finished (handled by
      # poll_training_completion_state) or the screen changed under us (e.g.
      # the emulator was restarted). Restart the cycle to re-detect it.
      state = poll_training_completion_state()
      if state:
        return state
      warning("Independent Training popup is gone, restarting the cycle to re-detect the screen.")
      return "restarted"
    if seconds_left <= 0:
      info("Independent Training popup shows 0:00:00 left, training finished.")
      return "zero"
    info(f"Independent Training popup shows {seconds_left // 60}m {seconds_left % 60}s left, waiting at the popup.")
    # Real-time countdown with the same progress display the fresh-start path
    # uses; +5s buffer covers the OCR reads' own duration. Raw time.sleep on
    # purpose: SLEEP_TIME_MULTIPLIER must not scale a real-time wait.
    total = seconds_left + 5
    print_progress(0, total)
    last_minute = total // 60
    slept = 0
    while slept < total and bot.is_bot_running:
      # Never sleep past the overall deadline: an OCR over-read (or a system
      # sleep that jumped the wall clock) must not strand the wait for hours.
      remaining_budget = int(max(0, deadline - time.time()))
      if remaining_budget <= 0:
        break
      chunk = min(15, total - slept, remaining_budget)
      time.sleep(chunk)
      slept += chunk
      minutes_left = (total - slept) // 60
      if minutes_left != last_minute:
        last_minute = minutes_left
        print_progress(slept, total)
    confirm = read_popup_time_left()
    if not bot.is_bot_running:
      return None
    if confirm is None:
      if dismiss_popup_ok():
        continue
      if device_action.locate(flow_templates["independent_training_popup"], min_search_time=0):
        warning("Could not re-read the popup timer to confirm the countdown.")
        return None
      # The popup closed before the confirm read: treat a following completion
      # screen as success instead of aborting the cycle.
      state = poll_training_completion_state()
      if state:
        return state
      warning("Independent Training popup is gone after the countdown, restarting the cycle to re-detect the screen.")
      return "restarted"
    debug(f"Popup timer re-read after the countdown: {confirm}s left.")
    if confirm <= 0:
      info("Independent Training popup shows 0:00:00 left, training finished.")
      return "zero"
    warning(f"Popup timer still shows {confirm}s left after the countdown, re-reading.")
  warning("Popup countdown did not reach zero in time.")
  return None

def click_popup_career_button(timeout_s=20):
  # Press the popup's green Career button until it leaves the screen: a tap during the popup's entrance animation can be swallowed, so keep pressing. False when the button never appeared or never left.
  deadline = time.time() + timeout_s
  clicks = 0
  while time.time() < deadline:
    if device_action.locate_and_click(flow_templates["career_independent_btn"], min_search_time=get_secs(1)):
      clicks += 1
      debug(f"Pressed the popup Career button (attempt {clicks}).")
      sleep(get_secs(1.5))
      continue
    if clicks:
      debug(f"Popup Career button gone after {clicks} press(es).")
      return True
    sleep(get_secs(1))
  if clicks:
    warning(f"Pressed the popup Career button {clicks} time(s) but it never left the popup.")
  else:
    warning("Career button not found in the Independent Training popup.")
  return False

def open_post_career_popup(timeout_s=20):
  # Click the Post-Career ribbon, then the popup's Career button. True when the popup button was clicked (navigation is verified by the caller).
  if not device_action.locate_and_click(flow_templates["post_career"], min_search_time=get_secs(2)):
    warning("Could not click the Post-Career button.")
    return False
  return click_popup_career_button(timeout_s)

def ensure_complete_career_screen(timeout_s=120):
  # Wait for the Complete Career screen: click OK on the overview shown first, and retry the Post-Career popup navigation when the game bounces back to the home screen. False when the screen never appears — callers must not trust a "no unspent points" check made on a foreign screen.
  deadline = time.time() + timeout_s
  retries = 0
  while time.time() < deadline:
    device_action.flush_screenshot_cache()
    if device_action.locate(flow_templates["overview"], min_search_time=0):
      info("Training overview screen detected, clicking OK.")
      wait_for_and_click("assets/buttons/ok_btn.png", timeout_s=get_secs(15))
    if device_action.locate(flow_templates["complete_career_btn"], min_search_time=0):
      # Confirm after a settle pause: right after navigation the screen can
      # still be covered by a transition overlay.
      sleep(get_secs(2))
      if device_action.locate(flow_templates["complete_career_btn"], min_search_time=0):
        return True
    if detect_career_state(min_search=0) == "post_career":
      if retries >= 3:
        warning("Still bouncing back to the home screen after 3 popup navigation attempts.")
        return False
      retries += 1
      warning(f"Home screen detected while waiting for the Complete Career screen, "
              f"retrying the Post-Career popup navigation (attempt {retries}/3).")
      if not open_post_career_popup():
        return False
    sleep(1)
  warning("Complete Career screen did not appear in time.")
  return False

def handle_post_career_state():
  # Post-Career ribbon: the training finished. Open its popup, collect the overview and finish the career from the Complete Career screen.
  info("Career state: Post-Career (training completed). Opening its popup.")
  if not open_post_career_popup():
    return False
  if not ensure_complete_career_screen():
    error("Complete Career screen did not appear after the popup's Career button.")
    return False
  info("Complete Career screen reached, finishing the leftover career.")
  if not complete_career(screen_verified=True):
    return False
  info("Finished the leftover career, restarting the cycle.")
  return True

def finish_from_training_popup():
  # Wait on the main-menu Independent Training popup timer, then finish the
  # career from whatever state the wait left us in.
  result = wait_independent_training_popup()
  if not result:
    return False
  if result == "restarted":
    # The screen changed under us (e.g. the emulator restarted): let the caller
    # restart the cycle so the current screen is re-detected.
    return True
  if result == "post_career":
    info("Training finished and the career already ended; handling the Post-Career state.")
    return handle_post_career_state()
  if result == "home":
    info("Training finished and the career is already collected; starting the next cycle.")
    return True
  if result != "zero":
    # The popup closed before the confirm read and the game already moved on
    # (overview / Complete Career screen): continue from there.
    if not ensure_complete_career_screen():
      error("Complete Career screen did not appear after the popup closed.")
      return False
    info("Complete Career screen reached, finishing the leftover career.")
    return complete_career(screen_verified=True)
  # Popup still open at 0:00:00: its Career button leads to the overview /
  # Complete Career screen (same path as the Post-Career popup).
  if not click_popup_career_button():
    return False
  if not ensure_complete_career_screen():
    error("Complete Career screen did not appear after the popup's Career button.")
    return False
  info("Complete Career screen reached, finishing the leftover career.")
  return complete_career(screen_verified=True)

def handle_training_independently_state():
  # Training Independently ribbon: a training is running. Open its popup and
  # wait there for the OCR timer to hit zero (saves sitting on the resource-
  # heavy training view; no polling needed since the timer is read directly).
  info("Career state: Training Independently (training in progress).")
  if not device_action.locate_and_click(flow_templates["training_independently"], min_search_time=get_secs(2)):
    # The popup may already be open (e.g. after an emulator restart); continue
    # on it instead of failing.
    if not device_action.locate(flow_templates["independent_training_popup"], min_search_time=0):
      warning("Could not click the Training Independently button.")
      return False
  return finish_from_training_popup()

def unspent_skill_points_visible(attempts=3):
  # Check for the unspent-points exclamation mark, retrying a few times: the icon can appear with a short animation.
  for attempt in range(1, attempts + 1):
    if device_action.locate("assets/ui/skill_exclamation.png", min_search_time=get_secs(2)):
      return True
    if attempt < attempts:
      sleep(get_secs(1.5))
  return False

def spend_all_skill_points(max_rounds=5, screen_verified=False):
  # On the Complete Career screen: while skill_exclamation.png shows unspent points, open the skill screen and buy, then continue (round 1: full cost-aware scan and plan, later rounds: first affordable skill).
  # Only trust a "no unspent points" result made on the confirmed Complete
  # Career screen: elsewhere the exclamation mark is naturally absent and the
  # points would be lost. screen_verified=True skips the wait when the caller
  # just confirmed the screen itself.
  if not screen_verified and not ensure_complete_career_screen():
    error("Not on the Complete Career screen, refusing to skip the skill-point spending.")
    return False
  for round_num in range(1, max_rounds + 1):
    if not unspent_skill_points_visible():
      debug("No unspent skill points detected.")
      return True
    info(f"Unspent skill points detected, opening the skill screen.")
    if not device_action.locate_and_click("assets/buttons/complete_career_skills_btn.png", min_search_time=get_secs(5)):
      warning("Could not find the Skills button on the Complete Career screen.")
      return False
    if round_num == 1:
      buy_skills_cost_aware()
    else:
      if execute_purchases(None, 40, buy_everything=True, first_only=True):
        sleep(get_secs(0.5))
        confirm_skill_purchases()
      else:
        info("No affordable skills found on the skill screen.")
        click_back_btn()
    sleep(get_secs(1))
  warning("Skill points still unspent after 5 buying rounds, continuing anyway.")
  return True

def detect_career_state(min_search=0.5):
  # Which home career-button state is visible ("post_career", "training_independently", "career_btn"), or None. min_search=0 does a single quick attempt per template (for polling loops).
  for name, template in (("post_career", flow_templates["post_career"]),
                         ("training_independently", flow_templates["training_independently"]),
                         ("career_btn", flow_templates["career_btn"])):
    if device_action.locate(template, min_search_time=get_secs(min_search), region_ltrb=game_window_ltrb()) is not None:
      return name
  return None

def detect_home_state(min_search_time=2.0):
  # Check all three home career-button states on one screenshot: much faster
  # than three sequential locate() searches when only one is present. Returns
  # the state name or None. min_search_time lets a transition settle.
  templates = {
    "post_career": flow_templates["post_career"],
    "training_independently": flow_templates["training_independently"],
    "career_btn": flow_templates["career_btn"],
  }
  deadline = time.time() + get_secs(min_search_time)
  while True:
    device_action.flush_screenshot_cache()
    screenshot = device_action.screenshot(region_ltrb=game_window_ltrb())
    matches = device_action.multi_match_templates(templates, screenshot=screenshot, threshold=0.8)
    for name in ("post_career", "training_independently", "career_btn"):
      if matches.get(name):
        return name
    if time.time() >= deadline:
      return None
    sleep(0.5)

def radio_card_is_evolve(radio, screenshot):
  # The evolve option has a coloured skill card to the right of its radio; the
  # "Don't evolve" row is white. Mean HSV saturation separates them cleanly.
  x, y, w, h = radio
  x1 = min(screenshot.shape[1], x + w + 10)
  x2 = min(screenshot.shape[1], x + 380)
  y1 = max(0, y - 5)
  y2 = min(screenshot.shape[0], y + h + 5)
  if x2 <= x1 or y2 <= y1:
    return False
  saturation = cv2.cvtColor(screenshot[y1:y2, x1:x2], cv2.COLOR_RGB2HSV)[:, :, 1]
  return float(saturation.mean()) >= EVOLUTION_CARD_MIN_SAT

def evolution_radios_to_click(radios, screenshot):
  # Two radios per skill (evolve above, Don't evolve below). Pair close
  # vertical neighbours and keep the top one. A lone leftover "Don't evolve"
  # radio is skipped instead of consuming the next skill's first radio.
  radios = sorted(radios, key=lambda box: box[1])
  targets = []
  i = 0
  while i < len(radios):
    if i + 1 < len(radios) and radios[i + 1][1] - radios[i][1] <= EVOLUTION_PAIR_MAX_GAP:
      if radio_card_is_evolve(radios[i], screenshot):
        targets.append(radios[i])
        i += 2
        continue
    i += 1
  return targets

def evolution_confirm_enabled(matches, screenshot):
  # The Confirm button matches the template in both states, but disabled is a
  # dark olive and enabled a bright green, so compare mean brightness.
  boxes = matches.get("confirm_btn")
  if not boxes:
    return False
  x, y, w, h = max(boxes, key=lambda box: box[1])
  inner = screenshot[y + 8:y + h - 8, x + 8:x + w - 8]
  if inner.size == 0:
    return False
  value = cv2.cvtColor(inner, cv2.COLOR_RGB2HSV)[:, :, 2]
  return float(value.mean()) >= EVOLUTION_CONFIRM_MIN_VALUE

def handle_skill_evolution():
  # Select the first (evolve) radio of every skill, scrolling for long lists,
  # then press Confirm once it switches to the enabled (bright green) state.
  evolution_templates = {
    "radio_btn": "assets/buttons/radio_btn.png",
    "confirm_btn": "assets/buttons/confirm_btn.png",
  }
  offset_x = constants.GAME_WINDOW_REGION[0]
  deadline = time.time() + get_secs(90)
  info("Skill Evolution screen detected, selecting the first option for each skill.")

  def scan():
    device_action.flush_screenshot_cache()
    shot = device_action.screenshot()
    found = device_action.multi_match_templates(evolution_templates, screenshot=shot, threshold=EVOLUTION_RADIO_THRESHOLD)
    return shot, found

  previous_targets = None
  selected = 0
  scrolls = 0
  while time.time() < deadline:
    screenshot, matches = scan()

    # Confirm is enabled once every skill has a choice.
    if evolution_confirm_enabled(matches, screenshot):
      break

    targets = evolution_radios_to_click(matches.get("radio_btn", []), screenshot)
    fingerprint = tuple((int(box[0]), int(box[1])) for box in targets)
    if targets and fingerprint == previous_targets:
      # The same radios still match after being clicked: they are already
      # selected, so stop clicking and scroll to the next section.
      targets = []
    previous_targets = fingerprint

    if targets:
      for box in targets:
        x, y, w, h = box
        device_action.click(target=(offset_x + x + w // 2, y + h // 2), text=f"Selected skill evolution at {box}.")
        selected += 1
        sleep(get_secs(0.3))
      sleep(get_secs(0.5))
      continue

    # Nothing to select on screen: scroll down; stop when the list stops moving.
    if scrolls >= EVOLUTION_MAX_SCROLLS:
      warning("Scroll limit reached on the Skill Evolution screen.")
      break
    before = screenshot
    bottom_x, bottom_y = constants.SKILL_SCROLL_BOTTOM_MOUSE_POS
    no_fling_swipe((bottom_x, bottom_y), (bottom_x, bottom_y - EVOLUTION_SCROLL_STEP_PX))
    scrolls += 1
    previous_targets = None
    sleep(get_secs(0.6))
    after = device_action.screenshot()
    if are_screenshots_same(before[:, 100:700], after[:, 100:700], diff_threshold=5):
      debug("Reached the end of the skill evolution list.")
      break

  screenshot, matches = scan()
  boxes = matches.get("confirm_btn")
  if not boxes:
    warning("Could not find the Skill Evolution Confirm button.")
    return False
  if not evolution_confirm_enabled(matches, screenshot):
    warning("Skill evolution Confirm is still disabled, clicking it anyway.")
  x, y, w, h = max(boxes, key=lambda box: box[1])
  device_action.click(target=(offset_x + x + w // 2, y + h // 2), text="Confirmed skill evolutions.")
  info(f"Selected {selected} skill evolution(s) and confirmed.")
  # The confirmation can be followed by one or two tap-only result screens
  # before the career rank screen. Advance them with safe taps (top-center,
  # clear of buttons), stopping once the next navigation button appears.
  for _ in range(4):
    sleep(get_secs(0.8))
    device_action.flush_screenshot_cache()
    shot = device_action.screenshot()
    if (device_action.match_template("assets/buttons/next_btn.png", shot, 0.8)
        or device_action.match_template("assets/buttons/to_home.png", shot, 0.8)):
      break
    tap_to_advance()
  return True

def complete_career_sequence():
  # The screens after Complete Career vary a lot between runs, so react to
  # whatever button is on screen instead of a fixed step list: click the first
  # recognized button in priority order until to_home appears (screen 28).
  # Cancel is only allowed after Finish: the Complete Career confirmation
  # (screen 19) has its own Cancel, and clicking that would abort the career.
  templates = {
    "to_home": "assets/buttons/to_home.png",
    "complete_career_btn": "assets/buttons/complete_career_btn.png",
    "finish": "assets/buttons/Finish.png",
    "next": "assets/buttons/next_btn.png",
    "next2": "assets/buttons/next2_btn.png",
    "confirm": "assets/buttons/confirm_btn.png",
    "ok_btn": "assets/buttons/ok_btn.png",
    "retry": "assets/buttons/retry_btn.png",
    "close_btn": "assets/buttons/close_btn.png",
    "cancel_btn": "assets/buttons/cancel_btn.png",
    "radio_btn": "assets/buttons/radio_btn.png",
    "no_btn": "assets/buttons/no_btn.png",
  }
  offset_x = constants.GAME_WINDOW_REGION[0]
  deadline = time.time() + get_secs(180)
  finished = False
  previous_click = None
  same_clicks = 0
  advance_taps = 0

  def click_box(box, name):
    x, y, w, h = box
    device_action.click(target=(offset_x + x + w // 2, y + h // 2), text=f"Clicked {name} match: {box}")

  info("Completing Career.")
  while time.time() < deadline:
    device_action.flush_screenshot_cache()
    screenshot = device_action.screenshot()
    matches = device_action.multi_match_templates(templates, screenshot=screenshot, threshold=0.8)
    # The "Confirm" dialog title shares confirm_btn's art: only the button row
    # (lower part of the portrait screen) is clickable, never the title.
    if matches.get("confirm"):
      matches["confirm"] = [box for box in matches["confirm"] if box[1] >= CONFIRM_TITLE_MAX_Y]

    # Skill Evolution screen (19.5): its Confirm starts disabled, so select the
    # options before the generic chain can press it. Radio buttons only appear
    # on this screen within the post-career flow.
    if matches.get("radio_btn"):
      if handle_skill_evolution():
        advance_taps = 0
        continue
      return False

    # to_home is the end of the sequence (Career Complete screen).
    if matches.get("to_home"):
      info("Home button found, returning home.")
      click_box(matches["to_home"][0], "to_home")
      break

    # Before Finish only the career-completion buttons are safe to click.
    if not finished:
      order = ("complete_career_btn", "finish")
    else:
      # Finish stays ahead of Cancel: a swallowed Finish tap leaves the
      # confirmation up, and Cancel there would abort the career.
      order = ("next", "next2", "no_btn", "confirm", "ok_btn", "retry", "close_btn", "finish", "cancel_btn")

    clicked = None
    for name in order:
      boxes = matches.get(name)
      if boxes:
        clicked = name
        if name == previous_click:
          same_clicks += 1
        else:
          previous_click = name
          same_clicks = 1
        info(f"Pressing {name}." if same_clicks == 1 else f"Pressing {name} ({same_clicks}).")
        click_box(boxes[0], name)
        if name == "finish":
          finished = True
        break

    if clicked:
      advance_taps = 0
      if same_clicks > 20:
        warning(f"Clicked {clicked} more than 20 times without progress, continuing to the home wait.")
        break
      sleep(get_secs(1))
      continue

    # Nothing recognized: a popup may be covering the screen. The follow-trainer
    # popup (Cancel / Follow) is dismissed with Cancel.
    if matches.get("cancel_btn"):
      advance_taps = 0
      info("Dismissing a popup with Cancel.")
      click_box(matches["cancel_btn"][0], "cancel_btn")
      sleep(get_secs(1))
      continue
    # Otherwise the game can sit on a tap-only screen (e.g. the skill evolution
    # result after confirming). Advance it with safe taps, bounded per stall.
    if advance_taps < MAX_ADVANCE_TAPS:
      advance_taps += 1
      tap_to_advance()
      sleep(get_secs(0.8))
      continue
    sleep(0.5)

  # Wait for the home screen, dismissing any leftover popups.
  home_deadline = time.time() + get_secs(60)
  while time.time() < home_deadline:
    if detect_home_state(min_search_time=0):
      info("Home screen reached after career completion.")
      return True
    dismiss_popups(max_rounds=1)
    sleep(0.5)

  warning("Did not reach home screen within timeout, continuing anyway.")
  return True

def complete_career(screen_verified=False):
  # Spend skill points, then walk the completion sequence to the home screen. screen_verified=True skips the Complete Career screen wait.
  if not spend_all_skill_points(screen_verified=screen_verified):
    return False
  return complete_career_sequence()

# ---------------------------------------------------------------------------
# Flow steps
# ---------------------------------------------------------------------------
def step_reach_home():
  # Wait until the home screen shows one of the three career button states,
  # actively navigating back when needed. Each round takes one screenshot and
  # matches every button at once (the same reactive chain as the completion
  # phase); the first match in the catching order is pressed. Popups come
  # first: a dialog titled "Confirm" only offers No/Yes, and its green title
  # also matches confirm_btn.png, so No must win before any navigation attempt.
  # cancel_btn is deliberately absent: on the Independent Training popup it
  # would abandon the running training. When every known button and popup
  # fails, a bounded safe-space tap advances unrecognized intro/notice screens.
  templates = {
    "no_btn": "assets/buttons/no_btn.png",
    "ok_2_btn": "assets/buttons/ok_2_btn.png",
    "ok_btn": "assets/buttons/ok_btn.png",
    "confirm_btn": "assets/buttons/confirm_btn.png",
    "close_btn": "assets/buttons/close_btn.png",
    "home_tab": flow_templates["home_tab"],
    "to_home_menu": flow_templates["to_home_menu"],
    "to_home": "assets/buttons/to_home.png",
    "back_btn": "assets/buttons/back_btn.png",
    "complete_career_btn": flow_templates["complete_career_btn"],
  }
  # Catching order. Navigation buttons come before close: the Menu overlay's
  # "To Home" is the direct way out, while its Close only returns to the
  # training view. The main menu's Home tab jumps straight home from any
  # random game screen, so it beats the slower to_home / back walk.
  order = ("no_btn", "ok_2_btn", "ok_btn", "confirm_btn", "home_tab", "to_home_menu", "to_home", "close_btn", "back_btn")
  offset_x = constants.GAME_WINDOW_REGION[0]
  deadline = time.time() + get_secs(60)
  advance_taps = 0
  device_action.check_if_connecting()
  while time.time() < deadline:
    state = detect_home_state()
    if state:
      info(f"Home screen detected ({state}).")
      return state
    device_action.flush_screenshot_cache()
    screenshot = device_action.screenshot(region_ltrb=game_window_ltrb())
    matches = device_action.multi_match_templates(templates, screenshot=screenshot, threshold=0.8)
    # The dialog title shares confirm_btn's art; only the button row is real.
    if matches.get("confirm_btn"):
      matches["confirm_btn"] = [box for box in matches["confirm_btn"] if box[1] >= CONFIRM_TITLE_MAX_Y]
    # Recover screens a previous run (or a finished training) may have left open.
    if matches.get("complete_career_btn"):
      info("Complete Career screen detected, finishing the leftover career first.")
      if not complete_career():
        return None
      advance_taps = 0
      deadline = time.time() + get_secs(30)
      continue
    clicked = None
    for name in order:
      boxes = matches.get(name)
      if boxes:
        clicked = name
        x, y, w, h = boxes[0]
        device_action.click(target=(offset_x + x + w // 2, y + h // 2), text=f"Clicked {name} to return home.")
        break
    if clicked:
      advance_taps = 0
      sleep(get_secs(3) if clicked in ("home_tab", "to_home_menu", "to_home") else get_secs(1.5))
      continue
    if advance_taps < MAX_ADVANCE_TAPS:
      if advance_taps == 0:
        info("No known navigation button or popup found, tapping to advance the screen.")
      tap_to_advance()
      advance_taps += 1
    sleep(0.5)
  error("Could not reach the home screen within 60 seconds.")
  return None

def select_load_list_slot(slot):
  # Click the Nth (1-based) "Load List" button on the My Agendas screen.
  for attempt in range(5):
    device_action.flush_screenshot_cache()
    screenshot = device_action.screenshot()
    boxes = device_action.match_template(flow_templates["load_list"], screenshot, threshold=0.85)
    if boxes:
      boxes.sort(key=lambda box: (box[1], box[0]))
      if len(boxes) >= slot:
        x, y, w, h = boxes[slot - 1]
        offset_x = constants.GAME_WINDOW_REGION[0]
        info(f"Clicking \"Load List\" slot {slot} of {len(boxes)} found.")
        device_action.click(target=(offset_x + x + w // 2, y + h // 2))
        return True
      info(f"Only found {len(boxes)} \"Load List\" button(s), need slot {slot}. Retrying.")
    sleep(1)
  error(f"Could not find \"Load List\" slot {slot} on the My Agendas screen.")
  return False

def reach_start_button(timeout_s=30):
  # Confirm the 0-2 load popups (overwrite preferred over close), close the agenda screen, then hit Start the moment it is reachable. Event-driven on purpose: with an empty agenda no popup appears, so a fixed sequence would waste ~10s searching for buttons already gone.
  deadline = time.time() + timeout_s
  while time.time() < deadline:
    device_action.flush_screenshot_cache()
    if device_action.locate_and_click(flow_templates["start_btn"], min_search_time=get_secs(0.5), region_ltrb=game_window_ltrb()):
      info("Start button clicked.")
      return True
    if device_action.locate_and_click(flow_templates["overwrite"], min_search_time=get_secs(1), region_ltrb=game_window_ltrb()):
      info("Confirmed overwrite popup.")
      sleep(1)
      continue
    if device_action.locate_and_click("assets/buttons/close_btn.png", min_search_time=get_secs(1), region_ltrb=game_window_ltrb()):
      info("Closed a screen with the close button.")
      sleep(1)
      continue
    sleep(0.5)
  error(f"Start button did not become reachable within {timeout_s} seconds.")
  return False

def confirm_training_started(timeout_s=30):
  # Verify the training actually began after Start!: the game can bounce back to the Support Formation screen (a "button gone" check would be fooled), and also flashes those screens in passing while the training view loads, so a bounce only counts after two sightings ~2s apart. Returns "started", "bounced" or "failed" (Start! never left the screen).
  deadline = time.time() + timeout_s
  bounce_sighted = False
  while time.time() < deadline:
    device_action.flush_screenshot_cache()
    if not bot.is_bot_running:
      return "failed"
    if device_action.locate(flow_templates["start_btn"], min_search_time=0):
      debug("Final Confirmation screen still visible, waiting for it to leave.")
      bounce_sighted = False
      sleep(1)
      continue
    if device_action.locate(flow_templates["start_career_button"], min_search_time=0):
      if not bounce_sighted:
        debug("Support Formation screen sighted after Start!, re-checking before calling it a bounce.")
        bounce_sighted = True
        sleep(get_secs(2))
        continue
      warning("Game bounced back to the Support Formation screen after Start!.")
      return "bounced"
    # Neither career setup screen is visible: the training view took over.
    return "started"
  warning("The Start! button never left the confirmation screen.")
  return "failed"

def recover_after_start_bounce(timeout_s=60):
  # Walk back home after a bounce and report the career state: returns "training_independently" when the training is running anyway (home ribbon or the Independent Training view on screen), the home state otherwise, or None when home is not reached in time.
  deadline = time.time() + timeout_s
  while time.time() < deadline:
    device_action.flush_screenshot_cache()
    if not bot.is_bot_running:
      return None
    # The Independent Training view has neither a back button nor a home
    # career button: once it is up, the training is running and there is
    # nowhere left to walk.
    if device_action.locate(flow_templates["independent_training_banner"], min_search_time=0):
      info("Independent Training view is on screen, the training is running.")
      return "training_independently"
    state = detect_career_state(min_search=0)
    if state:
      return state
    if device_action.locate_and_click("assets/buttons/back_btn.png", min_search_time=get_secs(0.5), region_ltrb=game_window_ltrb()):
      info("Clicked Back to leave the bounced screen.")
      sleep(get_secs(1.5))
      continue
    sleep(1)
  warning("Home screen not reached within the bounce recovery timeout.")
  return None

def navigate_home_from_training(timeout_s=30):
  # Leave the Independent Training view (screen 13) for the main home screen:
  # open the menu via the hamburger button, then click "To Home" (screen 13B).
  # Both buttons are tried each iteration and each only matches on its own screen (verified: menu_btn scores 0.73 on the open menu, below the 0.85 threshold), so the walk self-corrects regardless of order. True once a home career state is detected.
  sleep(get_secs(5))  # let the training view finish loading first
  deadline = time.time() + timeout_s
  while time.time() < deadline:
    device_action.flush_screenshot_cache()
    if not bot.is_bot_running:
      return False
    if detect_career_state(min_search=0):
      info("Home screen reached from the Independent Training view.")
      return True
    if device_action.locate_and_click(flow_templates["to_home_menu"], min_search_time=get_secs(1)):
      info("Clicked To Home in the menu.")
      sleep(get_secs(2))
      continue
    if device_action.locate_and_click(flow_templates["menu_btn"], min_search_time=get_secs(1)):
      debug("Opened the menu.")
      sleep(get_secs(1.5))
      continue
    dismiss_popups(max_rounds=1)
    sleep(1)
  warning("Could not navigate home from the Independent Training view.")
  return False

def run_auto_misc_tt(timeout_s=TT_MISC_TIMEOUT_S):
  # Optional team-trials run (--tt), started once the bot is back home with the
  # training still running and BEFORE the Independent Training popup is
  # opened. auto_misc.py runs its whole loop at import time, so it cannot be
  # imported: it is launched as a child process. It has no "done" return; its
  # own loop quit()s once it has been stuck on a screen without a known
  # button for ~20 polls, which is the end of the team-trials job. A hard
  # timeout guards against a child that never gets stuck.
  cmd = [sys.executable, "auto_misc.py", "--tt"]
  info(f"Running the optional team-trials task: {' '.join(cmd)}")
  debug(f"auto_misc resolves its device from config (use_adb={bot.use_adb}, device={bot.device_id}).")
  try:
    proc = subprocess.Popen(cmd, cwd=os.getcwd())
  except OSError as e:
    warning(f"Could not start auto_misc: {e}")
    return
  deadline = time.time() + timeout_s
  while proc.poll() is None and bot.is_bot_running and time.time() < deadline:
    time.sleep(1)
  if proc.poll() is None:
    if not bot.is_bot_running:
      info("Stop requested, ending the team-trials task early.")
    else:
      warning(f"Team-trials task did not finish within {timeout_s // 60} minutes, stopping it.")
    proc.terminate()
    try:
      proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
      proc.kill()
      proc.wait(timeout=10)
  # The child clicked around the game and kept its own screenshot cache, so
  # the parent's cached frame is stale.
  device_action.flush_screenshot_cache()
  if not bot.is_bot_running:
    return
  if proc.returncode == 0:
    info("Team-trials task finished, restarting the career cycle.")
  else:
    warning(f"Team-trials task exited with code {proc.returncode}, restarting the career cycle anyway.")

def run_career_cycle():
  # One full career loop: home -> career setup (screens 2-12) -> training (~50 min) -> overview -> skill points -> completion -> home again. Returns "completed" (ran start to finish), "restarted" (leftover handled or launch failed, loop back to the home screen) or "failed".
  # After an emulator restart the game can come back on any screen; detect the
  # popup or the training view before walking home.
  if device_action.locate(flow_templates["independent_training_popup"], min_search_time=0):
    info("Independent Training popup is already open, resuming the wait.")
    return "restarted" if finish_from_training_popup() else "failed"
  if device_action.locate(flow_templates["independent_training_banner"], min_search_time=0):
    info("Independent Training view is on screen, navigating home.")
    navigate_home_from_training()
  # Screen 1. Home screen: dispatch on the career button state. The popup in 1B (Independent Training) is handled inside the two career-state handlers below.
  info("Checking the home screen state.")
  state = step_reach_home()
  if not state:
    return "failed"
  if state == "post_career":
    if not handle_post_career_state():
      return "failed"
    return "restarted"  # leftover career finished, loop back to screen 1
  if state == "training_independently":
    if not handle_training_independently_state():
      return "failed"
    return "restarted"  # training finished, loop back to screen 1
  # state == "career_btn": no training running.
  info("No training found, starting a new career.")
  if not wait_for_and_click(flow_templates["career_btn"], timeout_s=get_secs(15)):
    return "failed"
  sleep(get_secs(1))

  # Screen 2. Scenario selection -> next
  info("Scenario selection, pressing next.")
  sleep(get_secs(1.5))
  if not wait_for_and_click("assets/buttons/next_btn.png", timeout_s=get_secs(30)):
    return "failed"

  # Screen 3. Trainee selection -> next
  info("Trainee selection, pressing next.")
  sleep(get_secs(1.5))
  if not wait_for_and_click("assets/buttons/next_btn.png", timeout_s=get_secs(30)):
    return "failed"

  # Screen 4. Legacy selection -> next
  info("Legacy selection, pressing next.")
  sleep(get_secs(1.5))
  if not wait_for_and_click("assets/buttons/next_btn.png", timeout_s=get_secs(30)):
    return "failed"

  # Screen 5. Support Formation (empty) -> friends card zone
  info("Support card selection, opening the Friends card zone.")
  sleep(get_secs(1.5))
  if not wait_for_and_click(flow_templates["add_friends"], timeout_s=get_secs(30)):
    return "failed"

  # Screen 6. Borrow Card popup: the card is picked via OCR search (--card)
  #     or the last login banner, which also dismisses the popup.
  if launch_args.card:
    info(f"Searching for support card \"{launch_args.card}\" via OCR.")
    if not select_card_by_ocr(launch_args.card):
      return "failed"
  else:
    info("No --card given, selecting the first card with the last login banner.")
    if not select_first_last_login_card():
      return "failed"

  # Screen 7. Support Formation (filled) -> start career
  info("Clicking start career.")
  sleep(get_secs(1))
  if not wait_for_and_click(flow_templates["start_career_button"], timeout_s=get_secs(30)):
    return "failed"

  # Screen 8. Final Confirmation (initial) -> select independent training
  #     (if not selected) -> edit
  info("Final confirmation screen.")
  sleep(get_secs(1.5))
  if device_action.locate(flow_templates["independent_training_active_btn"], min_search_time=get_secs(2), region_ltrb=game_window_ltrb()):
    info("Independent training is already selected.")
  else:
    info("Independent training not selected, selecting it.")
    if not wait_for_and_click(flow_templates["independent_training_btn"], timeout_s=get_secs(15)):
      return "failed"
  if not wait_for_and_click(flow_templates["edit_btn"], timeout_s=get_secs(15)):
    return "failed"

  # Screen 9. Agenda -> my agendas
  info("Opening My Agendas.")
  if not wait_for_and_click(flow_templates["my_agendas"], timeout_s=get_secs(15)):
    return "failed"

  # Screen 10. My Agendas -> load list slot
  info(f"Loading agenda list slot {launch_args.agenda}.")
  sleep(get_secs(0.5))
  if not select_load_list_slot(launch_args.agenda):
    return "failed"

  # Screens 11-12. Agenda (filled): confirm the loaded agenda (overwrite /
  #     continue popups, agenda screen close) and hit Start! on the filled
  #     Final Confirmation screen the moment it is reachable.
  info("Confirming the agenda and starting the training.")
  sleep(get_secs(0.5))
  if not reach_start_button():
    return "failed"

  # Screen 13. Independent Training: verify it actually began — the game can
  #     bounce back to the Support Formation screen right after the Start!
  #     click.
  info("Waiting for the training to start.")
  status = confirm_training_started()
  if status == "failed":
    return "failed"
  if status == "bounced":
    state = recover_after_start_bounce()
    if state == "training_independently":
      info("The training did start despite the bounce, continuing.")
    elif state in ("career_btn", "post_career"):
      warning(f"The training did not start (home shows the {state} state), restarting the cycle.")
      return "restarted"
    else:
      return "failed"

  # Screens 13-13B. The training runs in real time: navigate home (Menu ->
  #     To Home), then wait at the Independent Training popup for the OCR timer
  #     to hit zero instead of sitting on the resource-heavy training view.
  info("Navigating home to wait at the Independent Training popup to conserve system resources.")
  if not navigate_home_from_training():
    error("Could not navigate home from the Independent Training view.")
    return "failed"
  # --tt: the training is running and the bot is home with the popup still
  # closed, so run the team-trials task now. Restarting the cycle afterwards
  # re-detects the home state, opens the popup and waits for its timer.
  if launch_args.tt:
    run_auto_misc_tt()
    if bot.is_bot_running:
      info("Team-trials task done, restarting the cycle to reopen the training popup.")
    return "restarted"
  if not handle_training_independently_state():
    return "failed"
  info("Career cycle complete, back at the home screen.")
  return "completed"

def main():
  if not bot.use_adb:
    warning("This script is designed for portrait ADB (MumuPlayer). The Steam window path is not supported.")
  card_desc = launch_args.card if launch_args.card else "<no card set, will pick the last login card>"
  info(f"Independent training launcher starting. Card: {card_desc}, Agenda slot: {launch_args.agenda}.")
  if not focus_umamusume():
    error("Failed to focus Umamusume window")
    return
  if bot.use_adb and (adb_actions.device is None or not adb_alive()):
    error(f"No ADB connection to {bot.device_id}, exiting.")
    return
  cycle = 0
  try:
    while bot.is_bot_running:
      cycle += 1
      info(f"=== Training cycle {cycle} starting. ===")
      try:
        status = run_career_cycle()
      except device_action.BotStopException:
        raise
      except (AdbError, OSError) as e:
        # The emulator was closed/restarted mid-run: wait for ADB to come
        # back, then restart the cycle so the current screen is re-detected
        # (the popup/training view is handled at the top of run_career_cycle).
        warning(f"ADB connection lost ({e}), attempting to reconnect.")
        if not recover_adb_connection():
          error(f"Could not restore the ADB connection to {bot.device_id}, exiting.")
          break
        continue
      if status == "failed":
        error("Independent training flow failed, see logs above.")
        break
      # "completed" = full career cycle done, "restarted" = leftover handled;
      # both loop straight into the next cycle.
  except device_action.BotStopException:
    info("Bot stopped by hotkey.")
  bot.is_bot_running = False

if __name__ == "__main__":
  main()

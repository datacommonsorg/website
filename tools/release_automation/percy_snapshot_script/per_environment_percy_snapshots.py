# Copyright 2025 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#         https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""
This script is designed to run Percy snapshots for Data Commons in different environments (staging or production).
It navigates to specified URLs and takes snapshots using Percy.
It uses Selenium WebDriver for browser automation.
It is intended to be run in a CI/CD environment, such as Google Cloud Build.
A percy token is required to authenticate the snapshots.

Usage:
    npx percy exec -- python3 per_environment_percy_snapshots.py --env staging
"""

import argparse
import json
import os
import signal
import sys
import time

from percy import percy_snapshot
from selenium import webdriver
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

WAIT_TIMEOUT = 15
PAGE_LOAD_TIMEOUT = 60
SCRIPT_TIMEOUT = 60
SNAPSHOT_TIMEOUT = 120
DRIVER_QUIT_TIMEOUT = 15
URLS_FILE = "urls.json"


class SnapshotTimeoutError(TimeoutError):
  """Raised when a single snapshot exceeds SNAPSHOT_TIMEOUT."""


def _make_alarm_handler(message: str):
  def _handler(signum, frame):
    raise SnapshotTimeoutError(message)
  return _handler


def setup_webdriver():
  """Initializes and returns a Chrome WebDriver instance."""
  chrome_options = Options()
  chrome_options.add_argument("--headless")
  chrome_options.add_argument("--no-sandbox")
  chrome_options.add_argument("--disable-dev-shm-usage")
  chrome_options.add_argument("--window-size=1920,1080")

  try:
    # Explicitly use the chromedriver executable at its absolute path
    service = Service(executable_path="/usr/bin/chromedriver")
    driver = webdriver.Chrome(service=service, options=chrome_options)
    driver.set_page_load_timeout(PAGE_LOAD_TIMEOUT)
    driver.set_script_timeout(SCRIPT_TIMEOUT)
    return driver
  except Exception as e:
    raise RuntimeError(f"Failed to set up WebDriver: {e}")


def load_urls(base_url: str):
  """Loads URLs from a JSON file and constructs full URLs with options."""
  urls_to_snapshot = []
  try:
    with open(URLS_FILE, 'r') as f:
      urls_data = json.load(f)
    for entry in urls_data:
      if "name" not in entry or "path" not in entry:
        raise KeyError(f"Entry missing 'name' or 'path': {entry}")
      urls_to_snapshot.append({
          "name": entry["name"],
          "url": f"{base_url}{entry['path']}",
          "responsive": bool(entry.get("responsive", True)),
      })
    print(
        f"Successfully loaded {len(urls_to_snapshot)} URLs from {URLS_FILE}. ✅")
    return urls_to_snapshot
  except FileNotFoundError:
    print(f"Error: The URL file '{URLS_FILE}' was not found. ⚠️")
    exit(1)
  except json.JSONDecodeError:
    print(
        f"Error: Could not decode JSON from '{URLS_FILE}'. Check file format. 💔"
    )
    exit(1)
  except KeyError as e:
    print(
        f"Error: Missing expected key in '{URLS_FILE}'. Make sure each entry has 'name' and 'path'. Missing: {e} 🔍"
    )
    exit(1)


def _quit_driver_safely(driver, name: str):
  """Quits WebDriver with a bounded timeout so a wedged Chrome cannot hang cleanup."""
  use_alarm = hasattr(signal, "SIGALRM")
  prev_handler = None
  try:
    if use_alarm:
      prev_handler = signal.signal(
          signal.SIGALRM,
          _make_alarm_handler(
              f"driver.quit() timed out after {DRIVER_QUIT_TIMEOUT}s"))
      signal.alarm(DRIVER_QUIT_TIMEOUT)
    driver.quit()
  except Exception as e:
    print(
        f"[PID {os.getpid()}] Warning: driver.quit() failed for '{name}': {e} ⚠️"
    )
    service = getattr(driver, "service", None)
    proc = getattr(service, "process", None)
    if proc is not None:
      try:
        proc.kill()
      except Exception:
        pass
  finally:
    if use_alarm:
      signal.alarm(0)
      if prev_handler is not None:
        signal.signal(signal.SIGALRM, prev_handler)


def take_single_snapshot(name: str, url: str, responsive: bool = True):
  """Worker function to navigate to a single URL and take a Percy snapshot."""
  print(f"[PID {os.getpid()}] Starting snapshot for '{name}' at {url}...")
  driver = None
  use_alarm = hasattr(signal, "SIGALRM")
  prev_handler = None
  try:
    if use_alarm:
      prev_handler = signal.signal(
          signal.SIGALRM,
          _make_alarm_handler(
              f"Snapshot timed out after {SNAPSHOT_TIMEOUT}s"))
      signal.alarm(SNAPSHOT_TIMEOUT)

    # The driver is found on the PATH, no argument needed
    driver = setup_webdriver()
    driver.get(url)

    # Robust wait for the page to load completely.
    try:
      WebDriverWait(driver, WAIT_TIMEOUT).until(
          EC.presence_of_element_located((By.TAG_NAME, "body")))
      time.sleep(5)  # Additional sleep to ensure full rendering
      print(f"[PID {os.getpid()}] Page '{name}' loaded. ✅")
    except TimeoutException:
      print(
          f"[PID {os.getpid()}] Warning: Timed out waiting for primary element (body) on '{name}'. Proceeding with fallback sleep. ⏳"
      )
      time.sleep(5)

    percy_snapshot(driver, name, responsiveSnapshotCapture=responsive)
    print(f"[PID {os.getpid()}] Snapshot taken for '{name}'. Done. 🎉")
  except Exception as e:
    print(
        f"[PID {os.getpid()}] An error occurred while processing '{name}': {e} ❌"
    )
    return False
  finally:
    if use_alarm:
      signal.alarm(0)
      if prev_handler is not None:
        signal.signal(signal.SIGALRM, prev_handler)
    if driver:
      _quit_driver_safely(driver, name)

  return True


# --- Main Execution ---
def main():
  """Main function to parse arguments, setup, run snapshots, and clean up."""
  if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(line_buffering=True)
  if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(line_buffering=True)

  parser = argparse.ArgumentParser(
      description="Run Percy snapshots for specified environment.")
  parser.add_argument(
      "--env",
      choices=["staging", "production"],
      default="production",
      help="Target environment: staging or production (default: production)")
  parser.add_argument(
      "--delay",
      type=int,
      default=int(os.getenv("DELAY_SECONDS", "10")),
      help=
      "Delay in seconds between snapshots to respect rate limits (default: 10)")
  args = parser.parse_args()
  environment = args.env
  delay = args.delay

  BASE_URLS = {
      "staging": "https://staging.datacommons.org",
      "production": "https://datacommons.org"
  }

  shard_index = int(os.getenv("SHARD_INDEX", "0"))

  try:
    base_url = BASE_URLS.get(environment)
    if not base_url:
      raise ValueError(f"Invalid environment: {environment}")

    # Load all URLs
    all_urls = load_urls(base_url)
    total_urls = len(all_urls)

    # Get sharding info from environment variables
    total_shards = int(os.getenv("TOTAL_SHARDS", "1"))

    # Divide the workload
    chunk_size = (total_urls + total_shards - 1) // total_shards
    start = shard_index * chunk_size
    end = min(start + chunk_size, total_urls)
    shard_urls = all_urls[start:end]

    print(
        f"\n🔀 Shard {shard_index + 1}/{total_shards}: processing {len(shard_urls)} of {total_urls} URLs (index {start} to {end - 1}) with {delay}s delay between snapshots"
    )

    all_success = True
    for i, entry in enumerate(shard_urls):
      if i > 0 and delay > 0:
        print(f"⏳ Waiting {delay} seconds before next snapshot...")
        time.sleep(delay)
      if not take_single_snapshot(entry["name"], entry["url"],
                                  entry["responsive"]):
        all_success = False

    if all_success:
      print(
          f"\n✅ Shard {shard_index + 1}/{total_shards} completed all snapshots successfully."
      )
    else:
      print(
          f"\n❌ Shard {shard_index + 1}/{total_shards} encountered snapshot failures."
      )
      exit(1)

  except Exception as e:
    print(f"💥 An unexpected error occurred in shard {shard_index + 1}: {e}")
    exit(1)


if __name__ == "__main__":
  main()

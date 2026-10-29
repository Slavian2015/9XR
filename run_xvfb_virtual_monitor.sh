#!/usr/bin/env bash
set -euo pipefail

# Virtual monitor size (match Docker defaults requested)
VIRT_W=${VIRT_W:-5120}
VIRT_H=${VIRT_H:-2880}

# Xvfb display that hosts the "virtual monitor" where apps run
SOURCE_DISPLAY_NUM=${SOURCE_DISPLAY_NUM:-:99}

# Optional background image (equirectangular panorama) for the virtual root window
PANORAMA_PATH=${PANORAMA_PATH:-}

# Limit capture FPS to reduce CPU load (0/empty = capture every render frame)
CAPTURE_FPS=${CAPTURE_FPS:-}

XVFB_PID=""
OPENBOX_PID=""
APP_PIDS=()

wait_for_x() {
	local d="$1"
	for _ in $(seq 1 100); do
		if xdpyinfo -display "$d" >/dev/null 2>&1; then
			return 0
		fi
		sleep 0.05
	done
	xdpyinfo -display "$d" >/dev/null 2>&1
}

cleanup() {
	set +e
	for pid in "${APP_PIDS[@]:-}"; do
		kill "$pid" 2>/dev/null || true
	done
	[[ -n "${OPENBOX_PID}" ]] && kill "${OPENBOX_PID}" 2>/dev/null || true
	[[ -n "${XVFB_PID}" ]] && kill "${XVFB_PID}" 2>/dev/null || true
}
trap cleanup EXIT SIGINT SIGTERM

# Build binary if missing or outdated
if [[ ! -x "./spherical_monitor" || "./spherical_monitor.cpp" -nt "./spherical_monitor" ]]; then
	echo "Building spherical_monitor..."
	g++ spherical_monitor.cpp -o spherical_monitor -lglfw -lGL -lX11 -lXtst -lm
fi

echo "Starting Xvfb on ${SOURCE_DISPLAY_NUM} with ${VIRT_W}x${VIRT_H}..."
Xvfb "${SOURCE_DISPLAY_NUM}" -screen 0 "${VIRT_W}x${VIRT_H}x24" +extension GLX &
XVFB_PID=$!

wait_for_x "${SOURCE_DISPLAY_NUM}" || {
	echo "Xvfb did not become ready on ${SOURCE_DISPLAY_NUM}" >&2
	exit 1
}

# Minimal WM so windows behave nicely inside Xvfb
DISPLAY="${SOURCE_DISPLAY_NUM}" openbox &
OPENBOX_PID=$!

# Optional wallpaper on virtual root window
if [[ -n "${PANORAMA_PATH}" ]]; then
	if [[ -f "${PANORAMA_PATH}" ]]; then
		if command -v feh >/dev/null 2>&1; then
			DISPLAY="${SOURCE_DISPLAY_NUM}" feh --no-fehbg --bg-fill "${PANORAMA_PATH}" || true
			echo "Wallpaper set from PANORAMA_PATH=${PANORAMA_PATH}"
		else
			echo "PANORAMA_PATH is set but 'feh' is not installed" >&2
		fi
	else
		echo "PANORAMA_PATH file not found: ${PANORAMA_PATH}" >&2
	fi
fi

# Apps inside the virtual monitor
DISPLAY="${SOURCE_DISPLAY_NUM}" xeyes & APP_PIDS+=("$!")
DISPLAY="${SOURCE_DISPLAY_NUM}" xclock & APP_PIDS+=("$!")
DISPLAY="${SOURCE_DISPLAY_NUM}" glxgears & APP_PIDS+=("$!")

if command -v gnome-calculator >/dev/null 2>&1; then
	DISPLAY="${SOURCE_DISPLAY_NUM}" gnome-calculator & APP_PIDS+=("$!")
else
	echo "WARNING: 'gnome-calculator' not found. Install it: sudo apt install -y gnome-calculator" >&2
fi

echo "Starting spherical_monitor (render window stays on your current desktop)"
export CAPTURE_DISPLAY="${SOURCE_DISPLAY_NUM}"
if [[ -n "${CAPTURE_FPS}" ]]; then
	export CAPTURE_FPS
fi

# Default: capture the whole virtual root window. Optionally you can set:
#   TARGET_WINDOW_NAME="Calculator"  or  TARGET_WINDOW_ID=0x...
exec ./spherical_monitor

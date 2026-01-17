# SPE Amplifier Remote Control Server - Configuration
#
# Edit this file to configure the server for your setup.
# After making changes, restart the server for them to take effect.

# =============================================================================
# SERIAL CONNECTION
# =============================================================================

# Serial port URL - examples:
#   Local serial port:     "/dev/ttyUSB0" or "COM3"
#   RFC2217 network:       "rfc2217://192.168.1.100:9001"
#   Socket (raw TCP):      "socket://192.168.1.100:9001"
SERIAL_URL = "/dev/ttyUSB0"

# Serial port baud rate (typically 115200 for SPE Expert amplifiers)
SERIAL_BAUDRATE = 115200

# =============================================================================
# WEB SERVER
# =============================================================================

# Port for the web interface and WebSocket connections
WEBSOCKET_PORT = 8888

# =============================================================================
# LOGGING
# =============================================================================

# Log level: "DEBUG", "INFO", "WARNING", "ERROR"
# DEBUG shows raw serial data and detailed diagnostics
# INFO shows connection status and important events
LOG_LEVEL = "DEBUG"

# =============================================================================
# TIMING (Advanced - usually no need to change)
# =============================================================================

# Seconds to wait before retrying serial connection after failure
SERIAL_RECONNECT_DELAY = 5

# Polling interval when amplifier is in Operate mode or Transmitting (seconds)
POLL_INTERVAL_ACTIVE = 0.1

# Polling interval when amplifier is in Standby and not transmitting (seconds)
POLL_INTERVAL_IDLE = 1.0

# Timeout for considering the amplifier unresponsive (seconds)
# If no valid data is received within this time, serial shows as disconnected
SERIAL_RESPONSE_TIMEOUT = 5

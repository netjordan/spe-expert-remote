# SPE amplifiers remote control server
# Originally by OH2GEK, updated by G7SMD
#
# Refactored version with improved architecture:
# - Separate serial and WebSocket management
# - Multi-user support
# - Robust error handling and reconnection
# - Thread-safe communication
#
# Requirements: pip install tornado pyserial
#
# Usage:
#   python server.py          # Normal mode (INFO logging)
#   python server.py --debug  # Debug mode (DEBUG logging)

import argparse
import json
import logging
import os
import sys
import threading
import time
from queue import Queue, Empty
from typing import Optional, Set, Dict, Any

import serial
import tornado.httpserver
import tornado.ioloop
import tornado.web
import tornado.websocket

# Get the directory where this script is located
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(SCRIPT_DIR, 'web')

# Parse command line arguments
parser = argparse.ArgumentParser(description='SPE Amplifier Remote Control Server')
parser.add_argument('--debug', action='store_true', help='Enable debug logging (overrides config)')
args, _ = parser.parse_known_args()

# Import configuration from config.py
try:
    from config import (
        SERIAL_URL,
        SERIAL_BAUDRATE,
        WEBSOCKET_PORT,
        SERIAL_RECONNECT_DELAY,
        POLL_INTERVAL_ACTIVE,
        POLL_INTERVAL_IDLE,
        LOG_LEVEL,
        SERIAL_RESPONSE_TIMEOUT,
    )
    config_loaded = True
except ImportError:
    config_loaded = False
    # Default configuration
    SERIAL_URL = "/dev/ttyUSB0"
    SERIAL_BAUDRATE = 115200
    WEBSOCKET_PORT = 8888
    SERIAL_RECONNECT_DELAY = 5
    POLL_INTERVAL_ACTIVE = 0.1
    POLL_INTERVAL_IDLE = 1.0
    LOG_LEVEL = "INFO"
    SERIAL_RESPONSE_TIMEOUT = 5

# Configure logging (--debug overrides config)
if args.debug:
    log_level = logging.DEBUG
else:
    log_level = getattr(logging, LOG_LEVEL.upper(), logging.INFO)
logging.basicConfig(
    level=log_level,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger('SPE-Server')

if config_loaded:
    logger.debug("Configuration loaded from config.py")
else:
    logger.warning("config.py not found, using default configuration")

# Serial commands
COMMANDS = {
    'request': b"\x55\x55\x55\x01\x90\x90",
    'oper': b"\x55\x55\x55\x01\x0D\x0D",
    'antenna': b"\x55\x55\x55\x01\x04\x04",
    'input': b"\x55\x55\x55\x01\x01\x01",
    'tune': b"\x55\x55\x55\x01\x09\x09",
    'gain': b"\x55\x55\x55\x01\x0b\x0b",
}

# Lookup tables for parsing
BAND_MAP = {
    "00": "160m", "01": "80m", "02": "60m", "03": "40m",
    "04": "30m", "05": "20m", "06": "17m", "07": "15m",
    "08": "12m", "09": "10m", "10": "6m", "11": "4m"
}

WARNING_MAP = {
    "M": "ALARM AMPLIFIER",
    "A": "NO SELECTED ANTENNA",
    "S": "SWR ANTENNA",
    "B": "NO VALID BAND",
    "P": "POWER LIMIT EXCEEDED",
    "O": "OVERHEATING",
    "Y": "ATU NOT AVAILABLE",
    "W": "TUNING WITH NO POWER",
    "K": "ATU BYPASSED",
    "R": "POWER SWITCH HELD BY REMOTE",
    "T": "COMBINER OVERHEATING",
    "C": "COMBINER FAULT",
    "N": ""
}

ERROR_MAP = {
    "S": "SWR EXCEEDING LIMITS",
    "A": "AMPLIFIER PROTECTION",
    "D": "INPUT OVERDRIVING",
    "H": "EXCESS OVERHEATING",
    "C": "COMBINER FAULT",
    "N": ""
}


class SerialManager:
    """Manages the serial connection to the SPE amplifier independently of WebSocket clients."""

    def __init__(self, url: str, baudrate: int):
        self.url = url
        self.baudrate = baudrate
        self._serial: Optional[serial.Serial] = None
        self._lock = threading.Lock()
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._command_queue: Queue = Queue()
        self._last_data: Dict[str, Any] = {}
        self._data_lock = threading.Lock()
        self._connected = False
        self._last_json = ""
        self._last_valid_data_time: float = 0

    @property
    def is_connected(self) -> bool:
        """Check if serial port is connected and responding."""
        with self._lock:
            if not self._connected or self._serial is None:
                return False
            # Check if we've received valid data recently
            if self._last_valid_data_time == 0:
                return True  # Just connected, waiting for first response
            time_since_data = time.time() - self._last_valid_data_time
            if time_since_data > SERIAL_RESPONSE_TIMEOUT:
                logger.debug(f"No valid data for {time_since_data:.1f}s, considering disconnected")
                return False
            return True

    @property
    def last_data(self) -> Dict[str, Any]:
        """Get the last received data (thread-safe)."""
        with self._data_lock:
            return self._last_data.copy()

    @property
    def last_json(self) -> str:
        """Get the last JSON string (thread-safe)."""
        with self._data_lock:
            return self._last_json

    def start(self):
        """Start the serial manager thread."""
        if self._running:
            logger.debug("Serial manager already running")
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True, name="SerialManager")
        self._thread.start()
        logger.info("Serial manager started")
        logger.debug(f"Serial config: URL={self.url}, baudrate={self.baudrate}")

    def stop(self):
        """Stop the serial manager thread."""
        self._running = False
        if self._thread:
            self._thread.join(timeout=5)
        self._close_serial()
        logger.info("Serial manager stopped")

    def send_command(self, command: str):
        """Queue a command to be sent to the amplifier."""
        if command in COMMANDS:
            self._command_queue.put(command)
            logger.debug(f"Command queued: {command}")
        else:
            logger.warning(f"Unknown command: {command}")

    def _connect(self) -> bool:
        """Attempt to connect to the serial port."""
        with self._lock:
            if self._serial and self._serial.is_open:
                return True
            logger.debug(f"Attempting serial connection to {self.url}")
            try:
                self._serial = serial.serial_for_url(
                    self.url,
                    baudrate=self.baudrate,
                    bytesize=8,
                    parity=serial.PARITY_NONE,
                    stopbits=1,
                    timeout=1
                )
                self._serial.reset_input_buffer()
                self._connected = True
                self._last_valid_data_time = 0  # Reset, will be set on first valid response
                logger.info(f"Serial connected to {self.url}")
                logger.debug(f"Serial port settings: {self._serial.get_settings()}")
                return True
            except Exception as e:
                logger.error(f"Serial connection failed: {e}")
                logger.debug(f"Connection error details: {type(e).__name__}: {e}")
                self._connected = False
                return False

    def _close_serial(self):
        """Close the serial connection."""
        with self._lock:
            if self._serial:
                logger.debug("Closing serial connection")
                try:
                    self._serial.close()
                    logger.debug("Serial connection closed successfully")
                except Exception as e:
                    logger.error(f"Error closing serial: {e}")
                finally:
                    self._serial = None
                    self._connected = False
            else:
                logger.debug("Serial already closed")

    def _run(self):
        """Main serial communication loop."""
        last_request_time = 0
        poll_interval = POLL_INTERVAL_IDLE
        last_poll_interval = poll_interval
        data_count = 0
        error_count = 0

        logger.debug("Serial communication loop started")

        while self._running:
            try:
                # Ensure connection
                if not self._connect():
                    logger.debug(f"Connection failed, retrying in {SERIAL_RECONNECT_DELAY}s")
                    time.sleep(SERIAL_RECONNECT_DELAY)
                    continue

                # Process queued commands
                self._process_commands()

                # Request data periodically
                current_time = time.time()
                if current_time - last_request_time >= poll_interval:
                    self._send_request()
                    last_request_time = current_time

                # Read and parse response
                data = self._read_data()
                if data:
                    data_count += 1
                    if data_count % 100 == 0:
                        logger.debug(f"Received {data_count} data packets")

                    # Adjust polling rate based on state
                    new_poll_interval = POLL_INTERVAL_IDLE
                    if data.get('tx_status') == 'TX' or data.get('op_status') == 'Oper':
                        new_poll_interval = POLL_INTERVAL_ACTIVE

                    if new_poll_interval != last_poll_interval:
                        logger.debug(f"Poll interval changed: {last_poll_interval}s -> {new_poll_interval}s "
                                   f"(tx={data.get('tx_status')}, op={data.get('op_status')})")
                        last_poll_interval = new_poll_interval
                    poll_interval = new_poll_interval

                time.sleep(0.05)  # Small delay to prevent CPU spinning
                error_count = 0  # Reset error count on successful iteration

            except serial.SerialException as e:
                error_count += 1
                logger.error(f"Serial error (count={error_count}): {e}")
                self._close_serial()
                logger.debug(f"Waiting {SERIAL_RECONNECT_DELAY}s before reconnect")
                time.sleep(SERIAL_RECONNECT_DELAY)
            except Exception as e:
                error_count += 1
                logger.exception(f"Unexpected error in serial loop (count={error_count}): {e}")
                time.sleep(1)

        logger.debug("Serial communication loop ended")

    def _process_commands(self):
        """Process any queued commands."""
        queue_size = self._command_queue.qsize()
        if queue_size > 0:
            logger.debug(f"Processing {queue_size} queued command(s)")

        while not self._command_queue.empty():
            try:
                command = self._command_queue.get_nowait()
                if command in COMMANDS:
                    with self._lock:
                        if self._serial and self._serial.is_open:
                            cmd_bytes = COMMANDS[command]
                            self._serial.write(cmd_bytes)
                            self._serial.write(COMMANDS['request'])
                            logger.info(f"Command sent: {command}")
                            logger.debug(f"Command bytes: {cmd_bytes.hex()}")
                        else:
                            logger.warning(f"Cannot send command '{command}': serial not open")
            except Empty:
                break
            except Exception as e:
                logger.error(f"Error sending command: {e}")
                logger.debug(f"Command error details: {type(e).__name__}: {e}")

    def _send_request(self):
        """Send a data request to the amplifier."""
        with self._lock:
            if self._serial and self._serial.is_open:
                try:
                    self._serial.write(COMMANDS['request'])
                except Exception as e:
                    logger.error(f"Error sending request: {e}")
                    raise

    def _read_data(self) -> Optional[Dict[str, Any]]:
        """Read and parse data from the amplifier."""
        with self._lock:
            if not self._serial or not self._serial.is_open:
                return None

            bytes_waiting = self._serial.in_waiting
            if bytes_waiting < 1:
                return None

            logger.debug(f"Serial buffer has {bytes_waiting} bytes waiting")

            try:
                line = self._serial.readline()
                logger.debug(f"Read {len(line)} bytes from serial")
            except Exception as e:
                logger.error(f"Error reading serial: {e}")
                raise

        # Parse outside of lock
        return self._parse_data(line)

    def _parse_model(self, model_raw: str) -> tuple:
        """Parse model identifier and return (display_name, max_power).

        ID field values: "13K", "15K", "15T", "20K"
        The "T" suffix identifies a Taurus amplifier (e.g., 15T = 1.5K-Taurus)
        """
        # Model codes -> (display name, max watts)
        # Note: 15T = 1.5K-Taurus, others are -FA variants
        model_info = {
            '1K': ('1K-FA', 1000),
            '13K': ('1.3K-FA', 1300),
            '15K': ('1.5K-FA', 1500),
            '15T': ('1.5K-Taurus', 1500),
            '20K': ('2K-FA', 2000),
        }
        if model_raw in model_info:
            return model_info[model_raw]
        # Unknown model - return raw identifier
        return model_raw, 1500  # default to 1500W

    def _parse_data(self, line: bytes) -> Optional[Dict[str, Any]]:
        """Parse a line of data from the amplifier."""
        try:
            decoded = line.decode('utf-8', errors='ignore')
            parts = decoded.split(",")

            # Log raw data once to help identify model field
            if not hasattr(self, '_logged_raw') or not self._logged_raw:
                logger.debug(f"Raw serial data fields: {parts}")
                logger.debug(f"Field count: {len(parts)}")
                self._logged_raw = True

            if len(parts) != 22:
                logger.debug(f"Invalid data: expected 22 fields, got {len(parts)}")
                return None

            # Parse model from parts[1] (e.g., "13K" -> "1.3K-FA", 1300W)
            model_raw = parts[1].strip()
            model, max_power = self._parse_model(model_raw)
            logger.debug(f"Parsed model: {model_raw} -> {model} (max {max_power}W)")

            if parts[21].strip() not in ("\r\n", ""):
                # Check if it ends with newline
                if not parts[21].endswith("\n"):
                    return None

            # Parse operating status
            op_status = "Oper" if parts[2] == "O" else "Stby" if parts[2] == "S" else "Unknown"

            # Parse TX status
            tx_status = "RX" if parts[3] == "R" else "TX" if parts[3] == "T" else "Unknown"

            # Parse band
            band = BAND_MAP.get(parts[6], "Unknown")

            # Parse warning
            warning = WARNING_MAP.get(parts[18], "")
            if warning:
                logger.debug(f"Amplifier warning: {warning} (code={parts[18]})")

            # Parse error
            error = ERROR_MAP.get(parts[19], "")
            if error:
                logger.warning(f"Amplifier error: {error} (code={parts[19]})")

            # Parse TX antenna from field (first char is antenna number, second is ATU status)
            tx_ant_field = parts[7].strip()
            tx_antenna = tx_ant_field[0] if tx_ant_field else ""

            data = {
                "op_status": op_status,
                "tx_status": tx_status,
                "input": parts[5].strip(),
                "band": band,
                "tx_antenna": tx_antenna,
                "p_level": parts[9],
                "p_out": parts[10],
                "swr": parts[11],
                "aswr": parts[12],
                "voltage": parts[13],
                "drain": parts[14],
                "pa_temp": parts[15],
                "warnings": warning,
                "error": error,
                "serial_connected": True,
                "model": model,
                "max_power": max_power
            }

            # Update stored data thread-safely
            with self._data_lock:
                self._last_data = data
                self._last_json = json.dumps(data)

            # Update last valid data timestamp
            with self._lock:
                self._last_valid_data_time = time.time()

            return data

        except Exception as e:
            logger.debug(f"Error parsing data: {e}")
            return None


class ConnectionManager:
    """Manages all WebSocket client connections."""

    def __init__(self):
        self._clients: Set['WSHandler'] = set()
        self._lock = threading.Lock()

    def add_client(self, client: 'WSHandler'):
        """Add a new client connection."""
        with self._lock:
            self._clients.add(client)
            logger.info(f"Client connected. Total clients: {len(self._clients)}")

    def remove_client(self, client: 'WSHandler'):
        """Remove a client connection."""
        with self._lock:
            self._clients.discard(client)
            logger.info(f"Client disconnected. Total clients: {len(self._clients)}")

    @property
    def client_count(self) -> int:
        """Get the number of connected clients."""
        with self._lock:
            return len(self._clients)

    def broadcast(self, message: str):
        """Send a message to all connected clients."""
        with self._lock:
            clients = list(self._clients)

        for client in clients:
            try:
                client.write_message(message)
            except Exception as e:
                logger.error(f"Error broadcasting to client: {e}")


# Global managers
serial_manager: Optional[SerialManager] = None
connection_manager: Optional[ConnectionManager] = None


class WSHandler(tornado.websocket.WebSocketHandler):
    """WebSocket handler for client connections."""

    def check_origin(self, origin):
        """Allow connections from any origin."""
        return True

    def open(self):
        """Handle new WebSocket connection."""
        self.last_sent = ""
        self.last_send_time = 0
        self.client_id = id(self)

        logger.debug(f"WebSocket connection opened (client_id={self.client_id})")
        connection_manager.add_client(self)

        # Start periodic updates for this client
        self.update_callback = tornado.ioloop.PeriodicCallback(
            self._send_update, 200  # 200ms interval
        )
        self.update_callback.start()
        logger.debug(f"Started update callback for client {self.client_id}")

        # Send current state immediately
        current_json = serial_manager.last_json
        if current_json:
            try:
                self.write_message(current_json)
                self.last_sent = current_json
                self.last_send_time = time.time()
                logger.debug(f"Sent initial state to client {self.client_id}")
            except Exception as e:
                logger.error(f"Error sending initial state: {e}")

    def on_message(self, message: str):
        """Handle incoming messages from client."""
        command = message.strip().lower()

        # Validate command
        valid_commands = {'oper', 'antenna', 'input', 'tune', 'gain'}
        if command in valid_commands:
            serial_manager.send_command(command)
            logger.info(f"Received command from client: {command}")
        else:
            logger.warning(f"Invalid command received: {message}")

    def on_close(self):
        """Handle WebSocket connection close."""
        logger.debug(f"WebSocket connection closed (client_id={getattr(self, 'client_id', 'unknown')})")
        if hasattr(self, 'update_callback'):
            self.update_callback.stop()
            logger.debug(f"Stopped update callback for client {getattr(self, 'client_id', 'unknown')}")
        connection_manager.remove_client(self)

    def _send_update(self):
        """Send update to client if data has changed or timeout reached."""
        try:
            current_time = time.time()
            serial_connected = serial_manager.is_connected

            # Get current data and inject serial status
            current_data = serial_manager.last_data
            if current_data:
                current_data['serial_connected'] = serial_connected
                current_json = json.dumps(current_data)
            else:
                # No data yet, send just connection status
                current_json = json.dumps({"serial_connected": serial_connected})

            # Send if data changed or 15 seconds elapsed
            if (
                current_json != self.last_sent or
                current_time - self.last_send_time >= 15
            ):
                self.write_message(current_json)
                self.last_sent = current_json
                self.last_send_time = current_time

        except tornado.websocket.WebSocketClosedError:
            logger.debug("WebSocket closed during update")
            if hasattr(self, 'update_callback'):
                self.update_callback.stop()
        except Exception as e:
            logger.error(f"Error sending update: {e}")


class HealthHandler(tornado.web.RequestHandler):
    """Health check endpoint."""

    def get(self):
        """Return server health status."""
        status = {
            "status": "ok",
            "serial_connected": serial_manager.is_connected if serial_manager else False,
            "websocket_clients": connection_manager.client_count if connection_manager else 0
        }
        self.write(json.dumps(status))


class MainHandler(tornado.web.RequestHandler):
    """Serve the main HTML page."""

    def get(self):
        """Serve index.html."""
        index_path = os.path.join(WEB_DIR, 'index.html')
        if os.path.exists(index_path):
            self.set_header("Content-Type", "text/html")
            with open(index_path, 'r', encoding='utf-8') as f:
                self.write(f.read())
        else:
            self.set_status(404)
            self.write("index.html not found. Place it in the 'web' directory.")


def make_app() -> tornado.web.Application:
    """Create the Tornado application."""
    return tornado.web.Application([
        (r'/', MainHandler),
        (r'/ws', WSHandler),
        (r'/health', HealthHandler),
        # Serve static files from web directory
        (r'/(.*)', tornado.web.StaticFileHandler, {'path': WEB_DIR}),
    ])


def main():
    """Main entry point."""
    global serial_manager, connection_manager

    # Log startup configuration
    logger.info("=" * 50)
    logger.info("SPE Amplifier Remote Control Server")
    logger.info("=" * 50)
    logger.debug(f"Debug logging: enabled")
    logger.debug(f"Script directory: {SCRIPT_DIR}")
    logger.debug(f"Web directory: {WEB_DIR}")
    logger.info(f"Configuration:")
    logger.info(f"  Serial URL: {SERIAL_URL}")
    logger.info(f"  Serial baudrate: {SERIAL_BAUDRATE}")
    logger.info(f"  WebSocket port: {WEBSOCKET_PORT}")
    logger.debug(f"  Serial reconnect delay: {SERIAL_RECONNECT_DELAY}s")
    logger.debug(f"  Poll interval (active): {POLL_INTERVAL_ACTIVE}s")
    logger.debug(f"  Poll interval (idle): {POLL_INTERVAL_IDLE}s")

    # Initialize managers
    serial_manager = SerialManager(SERIAL_URL, SERIAL_BAUDRATE)
    connection_manager = ConnectionManager()
    logger.debug("Managers initialized")

    # Start serial manager
    serial_manager.start()

    # Create and start web server
    app = make_app()
    http_server = tornado.httpserver.HTTPServer(app)
    http_server.listen(WEBSOCKET_PORT)
    logger.debug("HTTP server started")

    logger.info(f"Server started on port {WEBSOCKET_PORT}")
    logger.info(f"Web interface: http://localhost:{WEBSOCKET_PORT}/")
    logger.info(f"WebSocket endpoint: ws://localhost:{WEBSOCKET_PORT}/ws")
    logger.info(f"Health endpoint: http://localhost:{WEBSOCKET_PORT}/health")

    try:
        tornado.ioloop.IOLoop.current().start()
    except KeyboardInterrupt:
        logger.info("Shutting down...")
    finally:
        serial_manager.stop()
        tornado.ioloop.IOLoop.current().stop()


if __name__ == "__main__":
    main()

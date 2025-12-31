import logging
import os
from datetime import datetime
from weijia_sim.common.paths import WEIJIA_BASE_DIR
enable_console: bool = True
enable_file: bool = False

def configure(*, console=None, file=None):
    global enable_console, enable_file
    if console is not None:
        enable_console = console
    if file is not None:
        enable_file = file
    SimLogger.reset()

class ColorFormatter(logging.Formatter):
    COLORS = {
        logging.DEBUG:    "\033[36m",  # Cyan
        logging.INFO:     "\033[38;2;220;240;220m",   # Soft white (not too bright)
        logging.WARNING:  "\033[33m",  # Yellow
        logging.ERROR:    "\033[31m",  # Red
        logging.CRITICAL: "\033[41m",  # Red background
    }

    RESET = "\033[0m"

    def format(self, record):
        color = self.COLORS.get(record.levelno, self.RESET)
        message = super().format(record)
        return f"{color}{message}{self.RESET}"

class SimLogger:
    """
    Logger utility that outputs to both console and file.
    Logs are written to output/simulation_log.txt
    """
    _instance = None
    _initialized = False

    @classmethod
    def reset(cls):
        cls._instance = None
        cls._initialized = False

    def __new__(cls,log_filename: str = None):
        if cls._instance is None:
            cls._instance = super(SimLogger, cls).__new__(cls)
        return cls._instance

    def __init__(self, log_filename: str = None):
        if not SimLogger._initialized:
            self.enable_console = enable_console
            self.enable_file = enable_file

            output_dir = os.path.join(WEIJIA_BASE_DIR, 'output')
            os.makedirs(output_dir, exist_ok=True)
            # Use custom filename if provided
            if log_filename is not None:
                self.log_filename = f"simulation_log_{log_filename}_{datetime.now().strftime('%m%d_%H%M')}.txt"
            else:
                # Default: timestamp
                self.log_filename = f"simulation_log_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
            log_filepath = os.path.join(output_dir, self.log_filename)

            # Configure logger
            self.logger = logging.getLogger('SimLogger')
            self.logger.setLevel(logging.INFO)

            # Remove existing handlers to avoid duplicates
            self.logger.handlers = []

            # File handler
            if self.enable_file:
                file_handler = logging.FileHandler(log_filepath, mode='w', encoding='utf-8')
                file_handler.setLevel(logging.INFO)
                file_formatter = logging.Formatter('%(message)s')
                file_handler.setFormatter(file_formatter)
                self.logger.addHandler(file_handler)

            # Console handler (colored)
            if self.enable_console:
                console_handler = logging.StreamHandler()
                console_handler.setLevel(logging.INFO)
                console_formatter = ColorFormatter('%(message)s')
                console_handler.setFormatter(console_formatter)
                self.logger.addHandler(console_handler)

            self.log_filepath = log_filepath
            SimLogger._initialized = True

    def info(self, message):
        """Log an info message"""
        self.logger.info(message)

    def warning(self, message):
        """Log a warning message"""
        self.logger.warning(message)

    def error(self, message):
        """Log an error message"""
        self.logger.error(message)

    def debug(self, message):
        """Log a debug message"""
        self.logger.debug(message)

    def get_log_filepath(self):
        """Get the path to the log file"""
        return self.log_filepath

def get_logger(filename=None):
    return SimLogger(log_filename=filename)

# Convenience functions that work like print()
def log(message):
    """Log a message (replacement for print)"""
    logger = get_logger()
    logger.info(str(message))


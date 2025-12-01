import logging
import os
from datetime import datetime

class SimLogger:
    """
    Logger utility that outputs to both console and file.
    Logs are written to output/simulation_log.txt
    """
    _instance = None
    _initialized = False
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(SimLogger, cls).__new__(cls)
        return cls._instance
    
    def __init__(self):
        if not SimLogger._initialized:
            # Create output directory if it doesn't exist
            base_dir = os.path.dirname(__file__)
            output_dir = os.path.join(base_dir, 'output')
            os.makedirs(output_dir, exist_ok=True)
            
            # Create log file with timestamp
            #log_filename = f"simulation_log_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
            log_filename = "simulation_log.txt"
            log_filepath = os.path.join(output_dir, log_filename)
            
            # Configure logger
            self.logger = logging.getLogger('SimLogger')
            self.logger.setLevel(logging.DEBUG)
            
            # Remove existing handlers to avoid duplicates
            self.logger.handlers = []
            
            # File handler
            file_handler = logging.FileHandler(log_filepath, mode='w', encoding='utf-8')
            file_handler.setLevel(logging.DEBUG)
            file_formatter = logging.Formatter('%(message)s')
            file_handler.setFormatter(file_formatter)
            self.logger.addHandler(file_handler)
            
            # Console handler
            console_handler = logging.StreamHandler()
            console_handler.setLevel(logging.DEBUG)
            console_formatter = logging.Formatter('%(message)s')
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

# Global logger instance
def get_logger():
    """Get the singleton logger instance"""
    return SimLogger()

# Convenience functions that work like print()
def log(message):
    """Log a message (replacement for print)"""
    logger = get_logger()
    logger.info(str(message))


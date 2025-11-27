import datetime

class SimTime:

    def __init__(self, time_value: datetime.datetime):
        """
        Initialize SimTime with an initial start time.

        :param start_time: datetime.datetime object representing the initial start time
        """
        self.time_value = time_value
    

    def get_current_time(self, offset: int) -> datetime.datetime:
        """
        Get the current simulation time with a minute offset.

        :param offset: int, number of minutes to add to start_time
        :return: datetime.datetime, resulting time
        """
        return self.time_value + datetime.timedelta(minutes=offset)
    def __sub__(self, other):
        """
        Subtract another SimTime object from this one to get the difference in minutes.

        :param other: SimTime
        :return: int, difference in minutes
        """
        if not isinstance(other, SimTime):
            raise TypeError("Subtraction only supported between SimTime instances.")
        delta = self.time_value - other.time_value
        # INSERT_YOUR_CODE
        return delta.total_seconds() / 60
        # INSERT_YOUR_CODE
    def __str__(self):
        return f"SimTime({self.time_value})"

    def __repr__(self):
        return f"SimTime(time_value={repr(self.time_value)})"
        s
    



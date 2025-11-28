import datetime

class SimTime:

    def __init__(self, time_value: datetime.datetime):
        """
        Initialize SimTime with an initial start time.

        :param start_time: datetime.datetime object representing the initial start time
        """
        self.time_value = time_value
    

    def get_time_by_offset(self, offset: int) -> "SimTime":
        """
        Get the current simulation time with a second offset.

        :param offset: int, number of seconds to add to start_time
        :return: SimTime, resulting time
        """
        return SimTime(self.time_value + datetime.timedelta(seconds=offset))

    def __sub__(self, other):
        """
        Subtract another SimTime object from this one to get the difference in seconds.

        :param other: SimTime
        :return: int, difference in seconds
        """
        if not isinstance(other, SimTime):
            raise TypeError("Subtraction only supported between SimTime instances.")
        delta = self.time_value - other.time_value
        return delta.total_seconds()
        
    def __str__(self):
        return self.time_value.strftime("%Y-%m-%d %H:%M:%S")

    def __repr__(self):
        return f"SimTime({self.time_value.strftime('%Y-%m-%d %H:%M:%S')})"

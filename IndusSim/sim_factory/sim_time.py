import datetime

class SimTime:

    def __init__(self, time_value: datetime.datetime):
        """
        Initialize SimTime with an initial start time.

        :param start_time: datetime.datetime object representing the initial start time
        """
        self.time_value = time_value

    @classmethod
    def from_hm(cls, hm: str, base_date: datetime.date | None = None) -> "SimTime":
        """
        Create a SimTime from a "HH:MM" or "HH:MM:SS" string.
        If base_date is not given, use an arbitrary fixed date.
        """
        if base_date is None:
            base_date = datetime.date.today()

        parts = [p.strip() for p in hm.split(":")]
        if len(parts) == 2:
            hour = int(parts[0])
            minute = int(parts[1])
            second = 0
        elif len(parts) == 3:
            hour = int(parts[0])
            minute = int(parts[1])
            second = int(parts[2])
        else:
            raise ValueError(f"Invalid time format (expected HH:MM or HH:MM:SS): {hm!r}")

        dt = datetime.datetime(
            year=base_date.year,
            month=base_date.month,
            day=base_date.day,
            hour=hour,
            minute=minute,
            second=second,
        )
        return cls(dt)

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

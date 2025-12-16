"""
Custom Store that extends SimPy Store to support custom selection policies.

Similar to FilterStore, but uses a select function that operates on the entire
items list and returns the selected item, rather than a filter function.
"""
from typing import TYPE_CHECKING, Any, Callable, Optional, Union

from simpy.core import BoundClass, Environment
from IndusSim.sim_factory.logger import log
from simpy.resources.store import Store, StoreGet, StorePut

class CustomStoreGet(StoreGet):
    def __init__(
        self,
        resource: 'CustomStore',
        select: Optional[Callable[[list], Any]] = None,
    ):
        # 如果 select 为 None，就表示使用默认 FIFO 行为（交给 Store 处理）
        self.select = select
        super().__init__(resource)

class CustomStore(Store):
    """Resource with *capacity* slots for storing arbitrary objects supporting
    custom selection policies.

    Like :class:`Store`, the *capacity* is unlimited by default and objects are
    put into the store in order. However, get requests can use a custom select
    function to choose which item to retrieve from the available items.

    The select function receives the entire items list and returns the item to
    be selected. This allows for complex selection logic like:
    - Select highest/lowest priority
    - Select fastest machine
    - Select by custom criteria

    """

    if TYPE_CHECKING:
        def get(
            self, select: Optional[Callable[[list], Any]] = None
        ) -> CustomStoreGet:
            """Request to get an *item* using the *select* function."""
            return CustomStoreGet(self, select)
    else:
        get = BoundClass(CustomStoreGet)

    def _do_get(self, event: StoreGet) -> Optional[bool]:
        """Handle get requests, including custom selection.

        Return value semantics (base class loop: `if not proceed: break`):

        ACTUAL BEHAVIOR IN PYTHON:
        - `not None` = `True` → Would BREAK the loop
        - `not True` = `False` → CONTINUES the loop
        - `not False` = `True` → Would BREAK the loop

        However, SimPy's Store/PriorityStore return None and they work correctly.
        This means either:
        1. Store only returns None when event is succeeded (so loop moves to next anyway)
        2. Base class has special handling for None
        3. The loop structure ensures None doesn't break when it shouldn't

        For FilterStore (which we're following), it always returns True:
        - Even when no match found (event not succeeded, stays in queue)
        - This ensures loop continues processing other events

        For CustomStoreGet: Follow FilterStore pattern - always return True.
        This ensures all waiting CustomStoreGet events get a chance when items arrive.
        """
        # Check if this is a CustomStoreGet with select function
        if isinstance(event, CustomStoreGet) and event.select is not None:
            # For CustomStoreGet, we always handle it ourselves (like FilterStore)
            # Only process if items are available
            if not self.items:
                # No items yet - keep waiting (base class will queue us)
                # Return True to indicate we're handling this request type
                return True
            
            # Use select function to choose item from items list
            selected_item = event.select(self.items)
            
            if selected_item is not None and selected_item in self.items:
                # Found and can select - remove item and succeed event
                self.items.remove(selected_item)
                event.succeed(selected_item)
                return True  # We handled it - event succeeded
            else:
                # Selection failed (returned None or item already taken)
                # Keep waiting for items - return True so we stay in queue
                return True

        # Default FIFO behavior → call parent class implementation
        return super()._do_get(event)


def select_policy_highest_int():
    """Test CustomStore by selecting the highest integer from a list (same pattern as play.py)."""
    env = Environment()
    store = CustomStore(env, capacity=10)
    
    # Custom selection: select highest value (same as play.py)
    select_highest = lambda items: max(items) if items else None
    select_lowest = lambda items: min(items) if items else None
    
    def producer():
        yield env.timeout(1)
        yield store.put(2)
        yield store.put(3)
        yield store.put(1)
    
    def consumer1():
        yield env.timeout(4)
        msg = yield store.get(select_highest)
        print(f'[{env.now:.1f}] consumer1: Got message {msg}')
    
    def consumer2():
        yield env.timeout(5)
        msg = yield store.get(select_lowest)
        print(f'[{env.now:.1f}] consumer2: Got message {msg}')
    
    env.process(producer())
    env.process(consumer1())
    env.process(consumer2())
    env.run(until=20)


def default_get_fifo():
    """Test that CustomStore.get() without select uses default FIFO behavior."""
    env = Environment()
    store = CustomStore(env, capacity=10)

    def producer():
        # 在不同时间点依次放入 3 个元素
        yield env.timeout(1)
        print(f'[{env.now:.1f}] producer: put 2')
        yield store.put(2)

        yield env.timeout(1)
        print(f'[{env.now:.1f}] producer: put 3')
        yield store.put(3)

        yield env.timeout(1)
        print(f'[{env.now:.1f}] producer: put 1')
        yield store.put(1)

    def consumer():
        # 稍晚一点开始取，保证 3 个都已经入库
        yield env.timeout(5)
        msg1 = yield store.get()   # 应该先拿到 2
        print(f'[{env.now:.1f}] consumer: Got {msg1} (expect 2)')

        msg2 = yield store.get()   # 然后 3
        print(f'[{env.now:.1f}] consumer: Got {msg2} (expect 3)')

        msg3 = yield store.get()   # 然后 1
        print(f'[{env.now:.1f}] consumer: Got {msg3} (expect 1)')

    env.process(producer())
    env.process(consumer())
    env.run(until=20 * 60)


if __name__ == "__main__":
    print("=== Test custom select (highest / lowest) ===")
    select_policy_highest_int()

    print("\n=== Test default FIFO get() ===")
    default_get_fifo()



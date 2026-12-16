class EventBus:
    def __init__(self):
        self.listeners = {}

    def subscribe(self, topic, listener):
        self.listeners.setdefault(topic, []).append(listener)

    def publish(self, topic, value):
        for listener in self.listeners.get(topic, ()):
            listener(value)

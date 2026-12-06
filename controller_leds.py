"""USB/dongle LED acknowledgements never block the controller motor loop."""
import threading
import time


class LEDWorker:
    def __init__(self, stop_event, backup_path, connections_factory=None):
        self.stop_event, self.backup_path = stop_event, backup_path
        self.connections_factory = connections_factory
        self.latest = None
        self.status = {'text': 'Connecting LED interfaces...', 'indices': []}
        self.thread = threading.Thread(target=self.run, daemon=True)

    def start(self):
        self.thread.start()

    def publish(self, packet):
        self.latest = (time.monotonic(), packet)

    def run(self):
        from controller_support import ControllerFleet
        from mach_led import LightingConnections
        connections = output = None
        try:
            connections = (self.connections_factory or LightingConnections)(self.backup_path)
            output = ControllerFleet(None, connections.drivers)
            last_discovery = -float('inf')
            while not self.stop_event.wait(0.01):
                now = time.monotonic()
                if now - last_discovery >= 2:
                    connections.refresh()
                    last_discovery = now
                latest = self.latest
                if latest:
                    received, packet = latest
                    if now - received > 0.5:
                        packet = {**packet, 'metrics': {'playing': False}, 'device_metrics': {}, 'amount': 0}
                    output.update(packet, now, rumble=False)
                errors = connections.errors + output.errors
                text = f'{len(connections.drivers)} LED interfaces connected'
                self.status = {'text': text + (' · ' + '; '.join(errors) if errors else ''), 'indices': list(connections.drivers)}
        except Exception as error:
            self.status = {'text': f'LED: {error}', 'indices': []}
        finally:
            if output:
                try:
                    output.close()
                except OSError:
                    pass
            if connections:
                connections.close()

    def close(self):
        self.stop_event.set()
        if self.thread.ident is not None:
            self.thread.join(timeout=3)

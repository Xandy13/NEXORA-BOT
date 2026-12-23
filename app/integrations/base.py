class Integration:
    name="base"; enabled=False
    def fetch(self): return []
class Disabled(Integration):
    def __init__(self,name): self.name=name

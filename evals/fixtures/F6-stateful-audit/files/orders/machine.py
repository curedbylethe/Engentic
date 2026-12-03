class Order:
    def __init__(self):
        self.state = 'draft'
    def pay(self):
        self.state = 'paid'
    def ship(self):
        self.state = 'shipped'
    def cancel(self):
        self.state = 'cancelled'
    def refund(self):
        self.state = 'refunded'

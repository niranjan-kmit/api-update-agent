function chargeCustomer(customerId, amount) {
  return stripe.charges.create({ customer: customerId, amount: amount });
}

module.exports = { chargeCustomer };

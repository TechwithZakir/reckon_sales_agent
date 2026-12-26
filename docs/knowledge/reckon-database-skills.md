# Database lookup skills

What the assistant can read from the app's own database. Each is switched on per company in Support assistant; personal ones need a verified customer.

## Meetings and appointments (`my_meetings`)

The contact's own meetings or appointments with this business: when, how and where.
- Reads: Sales Meeting
- Belongs to: prospect
- Fields: Meeting, Status, Starts, Ends, How, Where

## Your earlier requests (`my_conversations`)

The status of the contact's own earlier conversations or support requests with this business.
- Reads: Sales Conversation
- Belongs to: prospect
- Fields: Request number, Subject, Status, Last update, Resolved on

## Enquiry status (`my_lead_status`)

The status of the contact's own enquiry or lead with this business.
- Reads: CRM Lead
- Belongs to: crm_lead
- Fields: Status, Last update

## Orders and delivery (`my_orders`)

The contact's own sales orders: order number, date, status, delivery progress and total.
- Reads: Sales Order
- Belongs to: erp_customer
- Fields: Order, Order date, Status, Delivery, Delivered (%), Currency, Total

## Invoices and payment status (`my_invoices`)

The contact's own invoices: number, date, due date, amount, what is still unpaid and the payment status.
- Reads: Sales Invoice
- Belongs to: erp_customer
- Fields: Invoice, Date, Due date, Status, Currency, Total, Still to pay

## Shop products (`shop_products`)

Products, prices and stock from the company catalogue (commerce module). Public to any customer of that company.

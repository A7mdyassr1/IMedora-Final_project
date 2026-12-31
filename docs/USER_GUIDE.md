# IMedora - User guide

The interface is in Arabic and English (language button at the top) and works on a phone. What you see depends on your role.

## First steps in a new installation (administrator)

A new installation is empty. Fill it in this order, because each step needs the one before it:

1. **Organization administration**: the hospital's address (contracts need it), then departments and locations.
2. **Catalog**: the maintenance types `preventive` and `corrective`, then device categories, manufacturers and models.
   A maintenance type cannot be changed later.
3. **Users and permissions**: one account per person, with role, hospital and, for department staff, the department.
4. **Medical devices**: add the devices.
5. **Inventory and spare parts**: parts, their opening stock and minimum quantity.
6. **Maintenance schedules**: how often each device needs preventive maintenance.

Departments, catalog, devices and past maintenance can also come from Excel or CSV: **Data import**. Download the template, fill
it, choose the file, review, confirm. Nothing is saved before you confirm, and a file with errors cannot be confirmed.

## Who may do what

| | Administrator | Biomedical engineer | Technician | Department staff |
|---|---|---|---|---|
| Works in | all hospitals | own hospital | own hospital | own department |
| Devices | manage | manage | read | read |
| Report a problem | yes | yes | yes | yes |
| Assign tickets | yes | yes | only to themselves | no |
| Work on tickets, record maintenance | yes | yes | assigned tickets | no |
| Close a ticket | yes | yes | no | no |
| Schedules, contracts, companies | manage | manage | read, without prices | no |
| Stock | manage, with prices | manage, with prices | read, use parts | no |
| Risk and quality records | manage | manage | read | no |
| Analytics, AI assistant | yes | yes | yes | no |
| Categories, manufacturers, models, import | yes | yes | no | no |
| Maintenance types, departments, locations | yes | no | no | no |
| Users, audit log | yes | no | no | no |

## From a fault to a closed ticket

1. **Department staff**: *Report a problem*, choose the device, describe the fault, add up to three photos.
2. **Engineer**: open the ticket, set the priority, assign a technician. Set the device to *under maintenance* or *out of
   service* on its own page: the ticket does not change the device's status.
3. **Technician**: *In progress*. If a part is missing: *Waiting for parts*.
4. **Technician**: *Create maintenance record* in the ticket. Then open the record under *Maintenance records* and add the
   parts used; the stock goes down at once.
5. **Technician**: *Resolved*. This is possible only when the ticket has a maintenance record.
6. **Engineer**: check the work, set the device back to *active*, and close the ticket.

The administrator sees every step, with the person and the values before and after, in the **Audit log**.

## When something is refused

| Message or situation | Reason |
|---|---|
| A ticket cannot be resolved | It has no maintenance record yet |
| "Insufficient stock" | More parts than the hospital has; nothing was saved |
| A contract cannot be signed | Data is missing, often the hospital's address |
| A category or model cannot be deleted | It is in use |
| "Not verified" under an assistant answer | Check the answer in the record or manual before using it |

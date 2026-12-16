// Next would keep each customer for five minutes, which the stubs don't emulate.
const CRM_URL = "https://crm.example.com/v1";
const revalidate = 300;

export type Customer = { id: string; name: string; email: string };

async function get(path: string): Promise<Response> {
  return fetch(`${CRM_URL}${path}`, { headers: { Authorization: `Bearer ${process.env.CRM_API_KEY}` }, next: { revalidate } });
}

// One customer, or null when the CRM doesn't know the id. GET /customers/:id
export async function getCustomer(id: string): Promise<Customer | null> {
  const response = await get(`/customers/${encodeURIComponent(id)}`);
  if (response.status === 404) return null;
  if (!response.ok) throw new Error(`The CRM answered ${response.status}`);
  return (await response.json()) as Customer;
}

// Several customers, up to 100 ids a call, in the CRM's own order. Ids it doesn't know are left
// out. GET /customers?ids=a,b
export async function getCustomers(ids: string[]): Promise<Customer[]> {
  const response = await get(`/customers?ids=${ids.map(encodeURIComponent).join(",")}`);
  if (!response.ok) throw new Error(`The CRM answered ${response.status}`);
  const { customers } = (await response.json()) as { customers: Customer[] };
  return customers;
}

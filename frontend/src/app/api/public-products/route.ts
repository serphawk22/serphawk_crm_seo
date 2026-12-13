import type { NextRequest } from 'next/server';
import { companyFetch } from '@/lib/companyProxy';

export async function GET(request: NextRequest) {
  return companyFetch(request, '/products');
}

export function isFacilitatorApi(path: string): boolean;
export function isGcpClientFileRead(method: string, path: string): boolean;
export function isGcpProviderRoute(method: string, path: string): boolean;
export function fetchGcpEdge(request: Request, address: string, host: string, target: string,
                             body: Buffer, provider?: boolean): Promise<Response>;

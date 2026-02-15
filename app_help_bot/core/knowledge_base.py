"""
Knowledge Base - Pre-built knowledge about FleetStream for "fine-tuning" via context.

Since Gemini 1.5 Flash doesn't support traditional fine-tuning, we achieve
similar results by injecting structured domain knowledge into every prompt.
This acts as a "soft fine-tune" through context engineering.
"""

# Comprehensive FleetStream knowledge injected into every Gemini conversation
FLEETSTREAM_KNOWLEDGE = """
## FleetStream Architecture Deep Dive

### System Overview
FleetStream is a Company Car Sharing platform built as a Next.js 16 monolith.
It allows companies to manage their vehicle fleet, with employees able to reserve cars.
The app supports multiple external data sources (SQL Server, Firebase, Entra, SharePoint).

### Authentication Flow
1. User submits email/password to POST /api/auth/login
2. Server validates via bcryptjs hash comparison (src/lib/auth/password.js)
3. On success, a session cookie is set (src/lib/auth/session.js)
4. All protected routes call requireSession() which reads the cookie
5. Admin routes additionally call requireAdmin() which checks user.role === 'ADMIN'
6. Company routes call requireCompany() which verifies companyId membership

### Session Management
- Sessions are cookie-based (NOT JWT)
- Cookie name and config in src/lib/auth/session.js
- AUTH_SECRET env variable is used for session signing
- Sessions persist across page reloads via the cookie

### Data Source Architecture
The most unique feature. Each data layer can independently use different providers:

**Layers**: Users, Cars, Reservations
**Providers**: LOCAL (PostgreSQL), SQL_SERVER, FIREBASE, ENTRA, SHAREPOINT

Configuration per company stored in database (DataSourceConfig model).
When a request comes in:
1. API route calls data-source-manager to get the active provider for that layer
2. The appropriate connector is loaded (sql-server-*.js, firebase-users.js, etc.)
3. Connector executes the operation against the external source
4. Results are returned in a normalized format

### Database Schema (Prisma)
Key models:
- **User**: id, email, name, role (ADMIN/MEMBER), companyId, drivingLicence fields
- **Company**: id, name, joinCode, settings
- **Car**: id, brand, model, licensePlate, status, companyId
- **Reservation**: id, userId, carId, type (INSTANT/DATED), status, startDate, endDate
- **DataSourceConfig**: companyId, usersProvider, carsProvider, reservationsProvider
- **DataSourceCredentials**: companyId, layer, provider, encryptedCredentials
- **Invite**: id, email, companyId, token, used

### API Routes Reference
**Auth**: login, logout, register, set-password, session
**Companies**: current, join, create, data-source-config, credentials, test-firebase
**Users**: list, invite, update role, delete, driving-licence upload/delete
**Cars**: list, create, get, update, delete
**Reservations**: list, create, cancel/release/extend, history, pending-approvals, verify-pickup-code
**Admin**: data-source tables listing
**OpenAPI**: spec endpoint + Swagger UI at /api-docs

### Docker Services
- **fleetstream-app**: Next.js app on port 3000
- **fleetstream-db**: PostgreSQL 16 on port 5432
- **fleetstream-sqlserver**: SQL Server 2022 on port 1433 (optional, for external data)
- **fleetstream-ad-db**: SQL Server on port 1435 (optional, for Entra/AD data)
- **fleetstream-sharepoint-db**: SQL Server on port 1434 (optional, for SharePoint data)
- **ai-verification**: AI service on port 8080 (driving licence verification)
- **helpbot**: This help bot on port 8501

### Common Error Patterns & Fixes

**"Cannot read properties of undefined"**
Usually means a database query returned null. Check:
- Is the user logged in? (session might be null)
- Does the record exist? (check findUnique vs findFirst)
- Is companyId being passed correctly?

**"Unauthorized" / 401**
The requireSession() middleware couldn't find a valid session.
Fix: Ensure fetch calls include `credentials: 'include'`.

**"Forbidden" / 403**
Either requireAdmin() or requireCompany() failed.
Fix: Check user.role and user.companyId in the database.

**"Invalid input" / 422**
Zod validation failed. Check the schema definition in the API route file.

**"Data source not configured" / 503**
The company hasn't set up an external data source for that layer.
Fix: Go to company settings and configure the data source, or switch to LOCAL.

**Prisma P2002 (Unique constraint)**
Trying to create a record that violates a unique constraint.
Common: duplicate email, duplicate licence plate.

**Prisma P2025 (Record not found)**
Trying to update/delete a record that doesn't exist.
Check the ID being passed and that the record belongs to the correct company.

**ECONNREFUSED on localhost:5432**
PostgreSQL is not running or not accepting connections.
Fix: `docker compose up -d fleetstream-db` and wait for it to be ready.

### Multi-Tenancy
All data is isolated by companyId. Every query should include a companyId filter.
Users can only see data from their own company.
Admins can manage their company but not others.
The joinCode allows new users to join an existing company.
"""

# Few-shot examples for the bot to learn the response style
FEW_SHOT_EXAMPLES = """
## Example Interactions

### Example 1: Error Debugging
**User**: I'm getting "Cannot read properties of undefined (reading 'companyId')" when I try to list cars.
**Bot**: This error occurs in the cars API route when the session user object doesn't have a `companyId`.

**Root cause**: The user is logged in but hasn't joined a company yet.

**Where it happens**: `src/app/api/cars/route.js`
```javascript
// The requireCompany() check should catch this, but if you're calling
// the cars endpoint directly:
const { user } = await requireCompany();
// If user has no company, this returns a 403 response
```

**Fix**: Ensure the user has joined a company before accessing car endpoints:
1. Check frontend - redirect to company join/create page if no company
2. Verify the requireCompany() middleware is being used in the route
3. Check if the session cookie contains valid user data

### Example 2: Architecture Question
**User**: How does the reservation system work?
**Bot**: The reservation system supports two types: **Instant** and **Dated**.

**Flow**:
1. User calls `POST /api/reservations` with `type: "INSTANT"` or `type: "DATED"`
2. For INSTANT: Car is reserved immediately, pickup code generated
3. For DATED: Reservation is scheduled for future dates
4. The API checks car availability and user's driving licence status
5. Data stored in Reservation model with status tracking

**Key files**:
- `src/app/api/reservations/route.js` - List & create endpoints
- `src/app/api/reservations/[id]/route.js` - Cancel/release/extend
- `src/lib/reservations.js` - Business logic
- `prisma/schema.prisma` - Reservation model

### Example 3: Service Status
**User**: Check the status of the database
**Bot**: I'll check the PostgreSQL database status.

**Result**: PostgreSQL (fleetstream-db) on port 5432 is **healthy** ✓
- Connection established successfully
- Response time: 12ms

All database containers:
- PostgreSQL (primary): ✓ Running
- SQL Server (external): ✗ Not running (optional service)
"""


def get_knowledge_context() -> str:
    """Get the complete knowledge base for injection into Gemini context."""
    return f"{FLEETSTREAM_KNOWLEDGE}\n\n{FEW_SHOT_EXAMPLES}"

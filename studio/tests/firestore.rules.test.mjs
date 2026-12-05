/**
 * P2 AuthGate / Firestore rules unit coverage.
 *
 * Requires Firebase emulator. Run via:
 *   npx firebase emulators:exec --only firestore "node --test studio/tests/firestore.rules.test.mjs"
 *
 * Locks:
 * - Unauthenticated read denied
 * - Authenticated user without matching okp_silos claim denied
 * - Authenticated user with matching okp_silos claim allowed
 * - Platform admin (okp_admin) allowed
 * - Writes denied to browser clients
 */
import { readFileSync } from 'node:fs';
import { initializeTestEnvironment, assertSucceeds, assertFails } from '@firebase/rules-unit-testing';
import { doc, getDoc, setDoc } from 'firebase/firestore';

const RULES = readFileSync(new URL('../firestore.rules', import.meta.url), 'utf8');

let testEnv;

async function setup() {
  testEnv = await initializeTestEnvironment({
    projectId: 'okp-rules-test',
    firestore: { rules: RULES },
  });
}

async function teardown() {
  await testEnv.cleanup();
}

const path = 'tenants/p2-tenant/silos/p2-silo/knowledge/doc1';

async function testUnauthenticatedDenied() {
  const unauthed = testEnv.unauthenticatedContext();
  await assertFails(getDoc(doc(unauthed.firestore(), path)));
}

async function testMissingSiloClaimDenied() {
  const auth = testEnv.authenticatedContext('user1', { okp_silos: ['other-tenant/other-silo'] });
  await assertFails(getDoc(doc(auth.firestore(), path)));
}

async function testMatchingSiloClaimAllowed() {
  const auth = testEnv.authenticatedContext('user2', { okp_silos: ['p2-tenant/p2-silo'] });
  await assertSucceeds(getDoc(doc(auth.firestore(), path)));
}

async function testAdminAllowed() {
  const admin = testEnv.authenticatedContext('admin', { okp_admin: true });
  await assertSucceeds(getDoc(doc(admin.firestore(), path)));
}

async function testWriteDenied() {
  const auth = testEnv.authenticatedContext('user2', { okp_silos: ['p2-tenant/p2-silo'] });
  await assertFails(setDoc(doc(auth.firestore(), path), { data: 'x' }));
}

// Node test runner style
import { describe, it, before, after } from 'node:test';

describe('Firestore security rules (P2 AuthGate)', () => {
  before(setup);
  after(teardown);

  it('denies unauthenticated read', testUnauthenticatedDenied);
  it('denies authenticated user without matching silo claim', testMissingSiloClaimDenied);
  it('allows authenticated user with matching silo claim', testMatchingSiloClaimAllowed);
  it('allows platform admin', testAdminAllowed);
  it('denies writes from browser clients', testWriteDenied);
});

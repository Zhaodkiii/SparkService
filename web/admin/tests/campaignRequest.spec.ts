import { expect, it } from 'vitest';
import { campaignRequest } from '../src/utils/campaignRequest';

it('reuses only unresolved submissions with identical targets and content', () => {
  let sequence = 0;
  const request = campaignRequest(() => String(++sequence));
  const data = {bundle_id:'a', channels:['sms']};
  expect(request.key(data)).toBe('1');
  expect(request.key({...data})).toBe('1');
  data.channels.push('email');
  expect(request.key(data)).toBe('2');
  data.bundle_id = 'b';
  expect(request.key(data)).toBe('3');
  request.clear();
  expect(request.key(data)).toBe('4');
});

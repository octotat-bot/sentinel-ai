import LocalConsole from './LocalConsole';
import HostedConsole from './HostedConsole';

export default function Page() {
  return process.env.NEXT_PUBLIC_SENTINEL_MODE === 'live' ? <HostedConsole/> : <LocalConsole/>;
}

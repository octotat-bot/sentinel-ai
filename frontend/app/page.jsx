import LocalConsole from './LocalConsole';
import ReplayConsole from './ReplayConsole';

export default function Page() {
  return process.env.NEXT_PUBLIC_SENTINEL_MODE === 'replay' ? <ReplayConsole/> : <LocalConsole/>;
}

// Runs in an opaque sandbox. Only this port carries requests to the selected app.
(() => {
  const {port1:port, port2} = new MessageChannel();
  const pending = new Map();
  let started = false, next = 0;
  const fault = () => port.postMessage({type:'fault'});
  port.onmessage = async ({data}) => {
    if (started) {
      const pair = pending.get(data.id);
      if (!pair) return;
      pending.delete(data.id);
      if (data.error) pair.reject(new Error(data.error));
      else pair.resolve(new Response([204,205,304].includes(data.status) ? null : data.text,
        {status:data.status, headers:{'Content-Type':'application/json'}}));
      return;
    }
    started = true;
    window.addEventListener('error', fault);
    window.addEventListener('unhandledrejection', fault);
    window.fetch = async (input, init) => {
      if (!data.connected) throw new Error('No local API selected');
      const request = new Request(input, init);
      const url = new URL(request.url);
      if (url.origin !== location.origin || url.username || url.password || url.hash ||
          !['GET','POST','PUT','PATCH','DELETE'].includes(request.method)) {
        throw new Error('Only local JSON requests are supported');
      }
      const text = await request.text();
      if (text.length > 8192 || pending.size >= 8) throw new Error('Request limit reached');
      const options = {method:request.method, path:url.pathname+url.search, body:text ? JSON.parse(text) : null};
      return new Promise((resolve,reject) => {
        const id = ++next;
        pending.set(id, {resolve,reject});
        port.postMessage({type:'request',id,options});
      });
    };
    const style = document.createElement('style');
    style.textContent = data.css;
    document.head.append(style);
    const script = document.createElement('script');
    const url = URL.createObjectURL(new Blob([data.script], {type:'text/javascript'}));
    script.onload = () => { URL.revokeObjectURL(url); port.postMessage({type:'loaded'}); };
    script.onerror = fault;
    script.src = url;
    document.body.append(script);
  };
  parent.postMessage('aidc-preview-ready', location.origin, [port2]);
})();

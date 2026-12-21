# Testing a CSMS on your own machine

SimItNow, the simulator the shipped adapter drives, runs in the cloud. It connects to your CSMS over the internet, so a CSMS that listens on `localhost`, `127.0.0.1` or a private address such as `192.168.x.x` is out of reach. The run stops before it sends anything and tells you so.

For local development there are two ways around this.

1. Deploy the CSMS somewhere public, for example a staging environment. This is what a CI job needs.
2. Open a tunnel from a public address to the CSMS on your machine. Use it for a quick run while you develop.

## The short way

If you installed `ocpp-test` with pip and have a tunnel program called `cloudflared` on your `PATH`, one flag does the tunnel steps for you:

```bash
ocpp-test run --tunnel --csms-url ws://localhost:9000/ocpp --cp-id TEST01 --ocpp 1.6
```

Give the real local address of your CSMS, starting with `ws://`. The command starts the tunnel, runs the scenarios against its public address and stops the tunnel when the run ends, also when you press Ctrl-C. Before the run it prints one line with the public host name.

What to know before you use it:

- Your CSMS is reachable from the internet until the command ends. Anyone who has the address can try to connect, so do not use it with a CSMS that holds real customer data.
- It works for a plain `ws://` address on this machine or a private network. For a public address you do not need a tunnel, and for a `wss://` address on your own machine you open a tunnel by hand (below).
- `cloudflared` quick tunnels are free and need no account. They come with no uptime promise. The program is named here as an example and not as a recommendation.
- The report shows the address you typed, not the temporary public one.
- If your CSMS needs a Basic auth password, pass it with `--password` or `OCPP_TEST_PASSWORD`, not in the URL.
- The Docker image and the GitHub Action do not have the flag. A CSMS on your machine is not on the container's `localhost`, and the image has no tunnel program. Use the steps below, with the tunnel started as its own step.

## Using a tunnel by hand

A tunnel is a small program that gives your local port a public address. Many exist; ngrok and cloudflared are two common ones, named here as examples and not as a recommendation. Whichever you use, the steps are the same.

1. Start your CSMS and note its WebSocket port, say `9000`.
2. Start the tunnel and point it at that port. With ngrok, `ngrok http 9000`; with cloudflared, `cloudflared tunnel --url http://localhost:9000`.
3. Copy the public HTTPS address the tunnel prints, for example `https://abc123.example-tunnel.test`.
4. Change the scheme to `wss://` (the tunnel carries WebSocket traffic over the same address) and add the path your CSMS serves OCPP on:

   ```bash
   ocpp-test run --csms-url wss://abc123.example-tunnel.test/ocpp --cp-id TEST01 --ocpp 1.6
   ```

   Do not add the charge point id to the URL. The station adds its own.

5. Make sure the charge point id is known to your CSMS, the same as for a real station.

## Things to check

- WebSocket support: the tunnel must pass WebSocket upgrades. Most do; if the registration never gets answered, check the tunnel's own log first.
- OCPP subprotocol: the station asks for `ocpp1.6`, `ocpp2.0.1` or `ocpp2.1`. A proxy in front of your CSMS must pass the `Sec-WebSocket-Protocol` header through unchanged.
- Security profile: a tunnel that ends TLS for you means the CSMS sees plain WebSocket traffic. If your CSMS requires a Basic auth password, set it with `--password` or `OCPP_TEST_PASSWORD`, and use `--security-profile` to match what your CSMS expects.
- Hooks: a trigger hook is a shell command run by `ocpp-test` itself, so it can reach a CSMS on `localhost` even though the simulator cannot. That holds when you run `ocpp-test` from pip. With the Docker image or the GitHub Action the hook runs inside the container, where `localhost` is the container, not your machine.
- Exposure: anyone with the tunnel address can try to connect to your CSMS while the tunnel is open. Stop it when the run ends, and do not tunnel a CSMS that holds real customer data.
- Addresses: many free tunnels give you a new address on each start, so update `--csms-url` when it changes.

## In CI

A CI job that tests a CSMS started inside the job has the same problem: the simulator cannot see the runner's network. Either test a deployed environment, or start a tunnel as a step of the job before running `ocpp-test`.

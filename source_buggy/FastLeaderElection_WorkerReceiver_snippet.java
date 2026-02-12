// Excerpt from ZooKeeper 3.5.7 - FastLeaderElection.java
// Class: FastLeaderElection.Messenger.WorkerReceiver, method run()
// This is the BUGGY code (no handling of partial/malformed messages).

public void run() {
    Message response;
    while (!stop) {
        try {
            response = manager.pollRecvQueue(3000, TimeUnit.MILLISECONDS);
            if(response == null) continue;

            // The current protocol and two previous generations all send at least 28 bytes
            if (response.buffer.capacity() < 28) {
                LOG.error("Got a short response: " + response.buffer.capacity());
                continue;
            }

            boolean backCompatibility28 = (response.buffer.capacity() == 28);
            boolean backCompatibility40 = (response.buffer.capacity() == 40);

            response.buffer.clear();

            Notification n = new Notification();

            int rstate = response.buffer.getInt();        // can throw BufferUnderflowException
            long rleader = response.buffer.getLong();
            long rzxid = response.buffer.getLong();
            long relectionEpoch = response.buffer.getLong();
            long rpeerepoch;

            int version = 0x0;
            if (!backCompatibility28) {
                rpeerepoch = response.buffer.getLong();
                if (!backCompatibility40) {
                    version = response.buffer.getInt();
                } else {
                    LOG.info("Backward compatibility mode (36 bits), server id: {}", response.sid);
                }
            } else {
                LOG.info("Backward compatibility mode (28 bits), server id: {}", response.sid);
                rpeerepoch = ZxidUtils.getEpochFromZxid(rzxid);
            }

            QuorumVerifier rqv = null;

            if (version > 0x1) {
                int configLength = response.buffer.getInt();  // can be corrupted -> negative
                byte b[] = new byte[configLength];            // NegativeArraySizeException if configLength < 0
                response.buffer.get(b);                       // BufferUnderflowException if partial

                synchronized(self) {
                    try {
                        rqv = self.configFromString(new String(b));
                        // ... process reconfig ...
                    } catch (IOException e) {
                        LOG.error("Something went wrong while processing config received from {}", response.sid);
                    } catch (ConfigException e) {
                        LOG.error("Something went wrong while processing config received from {}", response.sid);
                    }
                }
            } else {
                LOG.info("Backward compatibility mode (before reconfig), server id: {}", response.sid);
            }
            // NO catch for BufferUnderflowException or NegativeArraySizeException - thread dies
            // ... rest of processing ...
        } catch (InterruptedException e) {
            LOG.warn("Interrupted Exception while waiting for new message" + e.toString());
        }
    }
    LOG.info("WorkerReceiver is down");
}

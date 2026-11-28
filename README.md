Project 2 ECE 573:

This project contains a simple FTP that transfers a file over UDP. The server simulates packet loss, andt he client retransmits outstanding packets when the timer expires.

1) Pre Requisite Setup:

Python 3 is required dto run both of the scripts. Two powershell command windows will also be needed in order to run the 'client.py' and 'server.py' scripts. There has also been an included 1 MB file named 'test_input.bin' that will be used throughout the demonstration.

2) Initiating the transfer

In the server Window we will start the receiver on UDP port '7735' with a 5% packet loss probability:

 - python3 .\server.py 7735 received.bin 0.05

 Once the server window has printed that it is 'Listening on UDP port 7735'. then we will send the file with window size '64' and a MSS of '500' bytes.

 - python3 .\client.py 127.0.0.1 7735 test_input.bin 64 500

 3) Showing logs and Validating the Received File

 During the transfer, the packet-loss message in the server window and the timeout message in the client window will look like the following respectfully.

  - Packet loss, sequence number = X
  - Timeout, sequence number = Y

The sequence numbers will vary per run, the server message will show that a packet was dropped, while the client window shows that the timer expired and that a retransmission has occured.

Once the server prints 'Saved receieved.bin', then the client will print its transfer time. For some added validity run the following command to validate the transfer was completed correctly.

 - (Get-FileHash .\test_input.bin).Hash -eq (Get-FileHash .\received.bin).Hash

 If the result is true, then that confirms that the files match! Both programs will exit after a successful transfer, so each step below will need to restart the programs.

 4) Task 1 - Changing the window size.

 When starting up the client, change the window from 64 to 1 to demonstrate the Stop-and-Wait.

 - python3 .\server.py 7735 received.bin 0.05
 - python3 .\client.py 127.0.0.1 7735 test_input.bin 1 500

 5) Task 2 - Change the MSS

 Now set the window size back to 64 and chang the MSS from 500 to 1000 bytes.

 - python3 .\server.py 7735 received.bin 0.05
 - python3 .\client.py 127.0.0.1 7735 test_input.bin 64 1000

 6) Task 3 - Change the Packet Loss Probability

 Now we will change the servers packet loss probability from 0.05 to 0.10 using the original window size of 64 and the MSS of 500 bytes.

 - python3 .\server.py 7735 received.bin 0.10
 - python3 .\client.py 127.0.0.1 7735 test_input.bin 64 500

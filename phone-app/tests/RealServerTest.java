import com.brokenbored.caller.core.*;
import java.util.*;
/** Optional: two Java endpoints through the REAL caller/wifi_server.py.
 *  Run tests/run-real-server-test.sh. Test passwords only, 127.0.0.1 only. */
public class RealServerTest {
 static class A implements AudioIo { volatile long heard; public void start(){}
  public short[] readFrame(){short[] f=new short[FRAME]; Arrays.fill(f,(short)1200); return f;}
  public void write(short[] p){heard+=p.length;} public void stop(){} }
 static SipEngine.Listener L(String n){ return new SipEngine.Listener(){
  public void registration(SipEngine e,boolean o,String d){System.out.println(n+" reg "+o);}
  public void incoming(SipEngine e,SipEngine.Call c){System.out.println(n+" incoming "+c.peer);}
  public void callChanged(SipEngine e,SipEngine.Call c){System.out.println(n+" "+c.state);}
  public void callEnded(SipEngine e,SipEngine.Call c){System.out.println(n+" ended "+c.endReason);} }; }
 public static void main(String[] a) throws Exception {
  int port=Integer.parseInt(a[0]); A pa=new A(), ga=new A();
  SipEngine program=new SipEngine("program",new SipAccount("127.0.0.1",port,"home","program","program-pw-test","tcp","rtp-tcp",null),L("program"),()->ga);
  SipEngine phone=new SipEngine("phone",new SipAccount("127.0.0.1",port,"home","phone","phone-pw-test","tcp","rtp-tcp",null),L("phone"),()->pa);
  program.connect(); phone.connect();
  phone.dial("program");
  long d=System.currentTimeMillis()+15000;
  while(program.call()==null && System.currentTimeMillis()<d) Thread.sleep(25);
  program.answer();
  while(System.currentTimeMillis()<d && !(phone.call()!=null && phone.call().state==SipEngine.State.CONNECTED && pa.heard>1600 && ga.heard>1600)) Thread.sleep(25);
  System.out.println("phoneHeard="+pa.heard+" programHeard="+ga.heard+" state="+(phone.call()==null?null:phone.call().state));
  if(pa.heard<=1600||ga.heard<=1600) throw new AssertionError("audio did not flow both ways through real server");
  phone.hangup(); Thread.sleep(800);
  System.out.println("REAL PYTHON SERVER TEST PASSED"); System.exit(0);
 }
}

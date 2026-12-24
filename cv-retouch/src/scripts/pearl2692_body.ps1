# Hand-registered body extension for the approved geometry of DSC_2692.
param([Parameter(Mandatory)][string]$OutDir,[double]$Strength=1,[switch]$Full)
$ErrorActionPreference="Stop"
$src='local/processed/pearl2692-01/final/DSC_2692_pearl.png'
if((Get-FileHash $src).Hash -ne '9678F486D1656649FC51A71995A29DA98482566263A1E3989D8ADB7E2DD93896'){throw "Unexpected portrait version"}
if($Strength -lt 0 -or $Strength -gt 1.2){throw "strength 0..1.2"}
if(Test-Path $OutDir){throw "Choose a fresh folder"}
Add-Type -AssemblyName System.Drawing
Add-Type -ReferencedAssemblies System.Drawing.Common,System.Drawing.Primitives,System.Runtime.InteropServices,System.Private.Windows.Core,System.Private.Windows.GdiPlus -TypeDefinition @'
using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
public static class PearlBody {
 const double S=3.225;
 static float[] Blur(float[] a,int w,int h,int r){
  var b=new float[a.Length];var c=new float[a.Length];
  for(int y=0;y<h;y++){
   int row=w*y;double sum=0;
   for(int x=-r;x<w;x++){
    if(x+r<w)sum+=a[row+x+r];if(x>r)sum-=a[row+x-r-1];
    if(x>=0)b[row+x]=(float)(sum/(2*r+1));
   }
  }
  for(int x=0;x<w;x++){
   double sum=0;
   for(int y=-r;y<h;y++){
    if(y+r<h)sum+=b[(y+r)*w+x];if(y>r)sum-=b[(y-r-1)*w+x];
    if(y>=0)c[y*w+x]=(float)(sum/(2*r+1));
   }
  }
  return c;
 }
 static float[] Soft(float[] a,int w,int h,int r)=>Blur(Blur(Blur(a,w,h,r),w,h,r),w,h,r);
 static double C(double v)=>Math.Min(1,Math.Max(0,v));
 static double G(double x,double y,double w,double h){
  double a=x*x/(w*w)+y*y/(h*h);
  return a>15?0:Math.Exp(-.5*a);
 }
 static void P(Graphics g,Brush b,params int[] p){
  var v=new PointF[p.Length/2];
  for(int i=0;i<v.Length;i++)v[i]=new PointF((float)(p[2*i]*S),(float)(p[2*i+1]*S));
  g.FillPolygon(b,v);
 }
 static void Paint(Graphics g,bool upper){
  Brush yes=Brushes.White,no=Brushes.Black;
  if(upper){
   // Neck, raised hand and forearm. Follow jaw and hair.
   P(g,yes,291,43,315,63,346,81,378,75,411,65,434,51,445,42,451,85,434,124,420,143,399,159,365,175,349,185,337,200,309,224,267,248,236,277,197,334,162,395,116,453,85,485,78,426,42,357,87,328,137,292,188,245,220,209,229,191,219,177,226,148,246,118,267,108,282,100,287,82);
   P(g,yes,139,258,162,244,183,195,211,196,216,211,166,265,140,279);
   P(g,yes,47,225,93,152,145,129,125,162,109,192,103,222,89,233);
   // Chest and shoulder
   P(g,yes,204,321,232,281,291,233,335,192,353,172,416,141,370,237,355,266,400,276,385,300,322,312,269,338,239,355,234,329,222,336);
   P(g,yes,417,170,431,176,436,194,416,222,410,254,405,268,400,265);
   P(g,yes,506,132,555,176,598,232,597,328,574,442,548,435,511,433,479,419,441,425,445,380,434,343,424,328,446,315,456,266,483,215,510,187);
   P(g,yes,364,175,412,137,433,126,421,158,433,170,407,241);
   P(g,yes,219,199,231,152,267,107,290,93,321,107,276,194);
   P(g,yes,477,213,506,156,528,180,493,257,446,314,460,240);
   P(g,yes,363,73,407,63,439,51,446,75,427,112,393,128);
   // Strap clasp, painted lines and jewellery
   P(g,no,515,168,533,166,546,181,530,185);
   P(g,no,229,281,249,262,273,293,293,277,324,268,357,256,330,280,296,309,268,344,250,352,246,320);
   P(g,no,261,260,322,218,308,248,278,276);
   P(g,no,302,268,325,246,354,217,328,254,313,264);
   P(g,no,333,177,431,115,435,124,405,148,350,180,360,185,333,191);
   g.FillEllipse(no,1066,635,38,39);g.FillEllipse(no,1113,655,43,45);
  }else{
   // Left of frame: preserve drape, chain and gold pendant
   P(g,yes,51,457,68,354,100,300,207,224,315,159,339,194,317,209,326,230,354,227,415,169,411,222,421,282,398,373,373,420,322,498,210,512,163,531,99,509);
   P(g,no,399,144,293,362,296,379,406,154);
   P(g,no,291,360,320,375,377,425,367,442,346,424,355,450,297,482,307,426);
   // Far thigh, wrist, resting hand
   P(g,yes,561,163,613,85,654,63,687,83,694,29,724,71,761,100,748,185,742,203,770,188,780,190,761,248,776,250,716,320,614,305,586,283,611,216);
   P(g,no,725,79,757,92,751,134,737,142);
   // Front calf and ankle, stopping at clear shoe strap
   P(g,yes,519,460,572,354,612,309,745,327,832,361,931,414,1032,469,1135,510,1182,532,1195,562,1187,602,1167,623,1099,646,1037,611,968,596,945,575,904,555,753,532,655,490);
   P(g,yes,963,561,1033,577,1108,638,1041,675,968,683,941,658,963,604);
   P(g,yes,940,649,985,642,1039,669,982,726,933,748,836,730,850,716,894,702);
   P(g,yes,600,480,678,501,706,515,698,533,590,510);
  }
 }
 static byte[] Bytes(Bitmap b,Rectangle rc,byte[] update=null){
  var data=b.LockBits(rc,update==null?ImageLockMode.ReadOnly:ImageLockMode.WriteOnly,PixelFormat.Format32bppArgb);
  var result=update??new byte[rc.Width*rc.Height*4];
  for(int y=0;y<rc.Height;y++){
   var row=IntPtr.Add(data.Scan0,y*data.Stride);
   if(update==null)Marshal.Copy(row,result,y*rc.Width*4,rc.Width*4);
   else Marshal.Copy(result,y*rc.Width*4,row,rc.Width*4);
  }
  b.UnlockBits(data);return result;
 }
 static void Pass(Bitmap frame,string dir,Rectangle rect,bool upper,double strength,byte[] reference=null){
  int w=rect.Width,h=rect.Height,n=w*h;
  var local=new Rectangle(0,0,w,h);
  var a=Bytes(frame,rect);
  var result=(byte[])a.Clone();
  byte[] mask;
  using(var im=new Bitmap(w,h)){
   using(var g=Graphics.FromImage(im))Paint(g,upper);
   mask=Bytes(im,local);
  }
  float[] lum=new float[n],matte=new float[n],spark=new float[n];
  var rng=new Random(2692);
  for(int i=0;i<n;i++){
   int j=i*4;
   double r=a[j+2],g=a[j+1],b=a[j];
   lum[i]=(float)(r*.2126+g*.7152+b*.0722);
   if(mask[j]==0||a[j+3]!=255)continue;
   if(upper){
    int u=i%w+rect.X-2900, v=i/w+rect.Y-1700;
    if(u>=0 && u<1150 && v>=0 && v<1200){
     int k=4*(v*1150+u);
     if(a[j]!=reference[k]||a[j+1]!=reference[k+1]||a[j+2]!=reference[k+2])continue;
    }
   }
   double skin=C((r-b-6)/13)*C((r-g-4)/10)*C((100-r+g)/22)*C((g-46)/36)*C((49-g+b)/17);
   matte[i]=(float)skin;
   if(upper&&rng.NextDouble()>.995)spark[i]=(float)rng.NextDouble();
  }
  var weight=Soft(matte,w,h,upper?12:19);
  var fine=Soft(lum,w,h,3);var med=Soft(lum,w,h,14);
  var broad=Soft(lum,w,h,45);
  if(upper)spark=Soft(spark,w,h,1);
  for(int i=0;i<n;i++){
   int j=4*i;
   double m=strength*Math.Min(matte[i],1.2*weight[i])*C((weight[i]-.15)/.63);
   if(m<.001)continue;
   double x=(i%w)/S,y=(i/w)/S;
   double v=lum[i],d=fine[i]-med[i];
   double edge=1/(1+d*d/65+(v-fine[i])*(v-fine[i])/95);
   double smooth=edge*((fine[i]-v)*.46+(med[i]-fine[i])*.64+(broad[i]-med[i])*.20);
   double light,shadow,shine,rose;
   if(upper){
    double arm=G(x+.78*(y-321)-170,y-320,25,93);
    double shoulder=G(x+.18*(y-286)-536,y-292,31,89);
    double hand=G(x+.86*(y-150)-313,y-153,19,61);
    double other=G(x-107,y-182,32,39);
    light=arm+shoulder+hand*.67+other*.63;
    shadow=G(x-467,y-333,25,56)+G(x-147,y-398,43,43)+G(x-296,y-83,36,33);
    shine=light*(.093+spark[i]*3.6)+.057*G(x-531,y-238,20,28);
    rose=G(x-522,y-249,70,79)+G(x-284,y-144,68,47);
   }else{
    double thigh=G(x+.89*(y-335)-199,y-336,62,105);
    double shin=G(x-814,y-.39*(x-814)-425,175,31);
    double wrist=G(x-.24*(157-y)-701,y-158,18,98);
    light=thigh+shin+G(x-1087,y-553,57,28)+wrist*.8;
    shadow=G(x-119,y-469,64,35)+G(x-667,y-.30*(x-667)-475,150,31)+G(x-955,y-550,40,27);
    shine=light*.072;
    rose=G(x-114,y-421,79,78)+G(x-690,y-234,60,80)+.7*G(x-963,y-541,55,33);
    m*=1-.5*C((x-892)/65)*C((y-558)/100);
    smooth*=.43;
   }
   double relief=(v-broad[i])*.045+light*4.5-shadow*6.5;
   double tone=C((v-54)/86)*C((262-v)/39);
   double warmth=C((a[j+1]-a[j]+5)/30);
   for(int c=0;c<3;c++){
    double original=a[j+c];
    double tint=c==0?7+8*warmth+rose*1.5:c==1?-2-rose*2.5:-5+rose*1.5;
    double t=original+smooth+tone*(tint+relief);
    t+=C(shine)*((c==1?244:255)-t);
    result[j+c]=(byte)Math.Round(255*C((original+(t-original)*m)/255));
   }
  }
  Bytes(frame,rect,result);
  using(var sheet=new Bitmap((int)Math.Round(2*w/S),(int)Math.Round(h/S)))
  using(var tile=new Bitmap(w,h))
  using(var gr=Graphics.FromImage(sheet)){
   gr.Clear(Color.Gray);gr.InterpolationMode=System.Drawing.Drawing2D.InterpolationMode.HighQualityBicubic;
   Bytes(tile,local,a);gr.DrawImage(tile,0,0,sheet.Width/2,sheet.Height);
   Bytes(tile,local,result);gr.DrawImage(tile,sheet.Width/2,0,sheet.Width/2,sheet.Height);
   sheet.Save(dir+(upper?"/upper.png":"/lower.png"),ImageFormat.Png);
  }
 }
 public static void Run(string src,string dir,double strength,bool full){
  using(var frame=new Bitmap(src))
  using(var sheet=new Bitmap(1600,1200))
  using(var g=Graphics.FromImage(sheet)){
   g.Clear(Color.FromArgb(137,137,140));g.InterpolationMode=System.Drawing.Drawing2D.InterpolationMode.HighQualityBicubic;
   g.DrawImage(frame,0,0,800,1200);
   using(var refCrop=new Bitmap(System.IO.Path.Combine(System.IO.Path.GetDirectoryName(src),"original.png"))){
    Pass(frame,dir,new Rectangle(2258,2580,2000,1677),true,strength,Bytes(refCrop,new Rectangle(0,0,1150,1200)));
   }
   Pass(frame,dir,new Rectangle(1290,5289,3967,2645),false,strength);
   g.DrawImage(frame,800,0,800,1200);
   sheet.Save(dir+"/compare.png",ImageFormat.Png);
   if(full)frame.Save(dir+"/DSC_2692_pearl_body.png",ImageFormat.Png);
  }
 }
}
'@
$dir=(New-Item -ItemType Directory -Path $OutDir).FullName
[PearlBody]::Run((Resolve-Path $src).Path,$dir,$Strength,$Full.IsPresent)
@{strength=$Strength;seed=2692;source=$src;source_sha256=(Get-FileHash $src).Hash;script_sha256=(Get-FileHash $PSCommandPath).Hash}|ConvertTo-Json|Set-Content "$dir/settings.json" -Encoding utf8

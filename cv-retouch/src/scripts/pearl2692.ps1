# One-frame, hand-registered CV experiment. Run from cv-retouch.
param([Parameter(Mandatory)][string]$OutDir,[double]$Strength=1,[switch]$Full)
$ErrorActionPreference="Stop"
$src="local/inputs/DSC_2692.png"
if ((Get-FileHash $src).Hash -ne '9cd192500d134318511f62db18b52d46c49c0473ef9e60b37373da2a5e67ab05'){throw "wrong frame"}
if ($Strength -lt 0 -or $Strength -gt 1.3){throw "strength 0..1.3"}
Add-Type -AssemblyName System.Drawing
Add-Type -ReferencedAssemblies System.Drawing.Common,System.Drawing.Primitives,System.Runtime.InteropServices,System.Private.Windows.Core,System.Private.Windows.GdiPlus -TypeDefinition @'
using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
public static class Pearl2692 {
 const int W=1150,H=1200,N=W*H;
 static double Sq(double t)=>t*t;
 static double Clamp(double t)=>Math.Min(1,Math.Max(0,t));
 static double Bell(double t)=>t>12?0:Math.Exp(-.5*t);
 static double G(double x,double y,double w,double h)=>Bell(Sq(x/w)+Sq(y/h));
 static double[] Blur(double[] a,int r){
  var b=new double[N];var c=new double[N];
  for(int y=0;y<H;y++){
   int row=W*y; double s=0;
   for(int x=-r;x<W;x++){
    if(x+r<W)s+=a[row+x+r];
    if(x>r)s-=a[row+x-r-1];
    if(x>=0)b[row+x]=s/(2*r+1);
   }
  }
  for(int x=0;x<W;x++){
   double s=0;
   for(int y=-r;y<H;y++){
    if(y+r<H)s+=b[(y+r)*W+x];
    if(y>r)s-=b[(y-r-1)*W+x];
    if(y>=0)c[y*W+x]=s/(2*r+1);
   }
  }
  return c;
 }
 static double[] Soft(double[] a,int r)=>Blur(Blur(Blur(a,r),r),r);
 static void Poly(Graphics g,Brush b,params int[] points){
  Point[] v=new Point[points.Length/2];
  for(int i=0;i<v.Length;i++)v[i]=new Point(points[2*i],points[2*i+1]);
  g.FillPolygon(b,v);
 }
 static byte[] Read(Bitmap bmp,Rectangle rect,bool write,byte[] bytes=null){
  var d=bmp.LockBits(rect,write?ImageLockMode.WriteOnly:ImageLockMode.ReadOnly,PixelFormat.Format32bppArgb);
  if(!write)bytes=new byte[4*N];
  for(int y=0;y<H;y++){
   IntPtr row=IntPtr.Add(d.Scan0,y*d.Stride);
   if(write)Marshal.Copy(bytes,y*4*W,row,4*W);
   else Marshal.Copy(row,bytes,y*4*W,4*W);
  }
  bmp.UnlockBits(d);return bytes;
 }
 public static void Run(string src,string dir,double strength,bool full){
  var rect=new Rectangle(2900,1700,W,H);
  using(var frame=new Bitmap(src))
  using(var mask=new Bitmap(W,H))
  using(var crop=new Bitmap(W,H)){
   byte[] a=Read(frame,rect,false),o=(byte[])a.Clone();
   var local=new Rectangle(0,0,W,H);
   Read(crop,local,true,a);crop.Save(dir+"/original.png",ImageFormat.Png);
   using(var g=Graphics.FromImage(mask)){
    var no=Brushes.Black;
    Poly(g,Brushes.White,232,545,338,523,425,471,539,463,581,482,655,461,789,489,906,531,855,673,792,767,879,732,801,854,855,921,742,1039,598,1090,488,1113,414,1083,332,998,270,859,337,828,216,717,225,610);
    Poly(g,no,250,504,380,482,452,487,504,553,507,571,451,557,384,558,304,534);
    Poly(g,no,659,596,700,551,770,527,856,548,918,572,876,610,824,616,775,597,713,587);
    g.FillEllipse(no,475,753,53,36);g.FillEllipse(no,580,766,55,33);
   }
   byte[] m=Read(mask,local,false);
   double[] f=new double[N],l=new double[N];
   for(int i=0;i<N;i++){
    f[i]=m[i*4]/255.0;
    l[i]=.2126*a[4*i+2]+.7152*a[4*i+1]+.0722*a[4*i];
   }
   f=Soft(f,10);
   var low=Soft(l,3);var mid=Soft(l,13);var wide=Soft(l,32);
   var rng=new Random(2692);
   double[] flecks=new double[N];
   for(int i=0;i<N;i++){
    double z=rng.NextDouble();
    if(z>.984)flecks[i]=Math.Pow((z-.984)/.016,3);
   }
   var glint=Soft(flecks,1);var halo=Soft(flecks,3);
   for(int y=410;y<1150;y++)for(int x=170;x<950;x++){
    int i=y*W+x,j=i*4;
    if(f[i]<.0001||a[j+3]!=255)continue;
    double mark=Math.Sqrt(Sq(x-351)+Sq(y-622));
    if(mark<11)continue;
    double v=l[i], edge=1/(1+Sq((low[i]-mid[i])/9)+Sq((v-low[i])/12));
    double lip=G(x-537,y-928-.11*(x-530),108,47);
    double left=G(x-416,y-580-.0004*Sq(x-417),57,8);
    double right=G(x-758,y-628-.24*(x-750),60,9);
    double lid=G(x-441,y-481-.20*(x-440),49,9)+G(x-768,y-519-.10*(x-764),50,10);
    double cheeks=G(x-382,y-664,65,60)+G(x-760,y-702,65,51);
    double nose=G(x-570,y-742,19,14),bridge=G(x-585+.16*(y-586),y-587,13,65);
    double bow=G(x-547,y-870-.12*(x-547)+.45*Math.Abs(x-547),22,3.2);
    double lower=G(x-536,y-957-.10*(x-536)+.001*Sq(x-536),51,6);
    double sheen=left+right+lid*.82;
    double rim=G(x-416,y-580-.0004*Sq(x-417),52,2.6)+G(x-757,y-628-.24*(x-750),49,2.8);
    double shine=Clamp(.27*sheen+.12*rim+.065*cheeks+.35*nose+.13*bridge+.44*bow+.17*lower
      +.53*G(x-573,y-741,6,5)+.23*G(x-551,y-956,21,3));
    double spec=Clamp(cheeks*.82+sheen*1.45+lower*1.45+bow);
    shine+=spec*(glint[i]*6.4+halo[i]*2+Math.Max(0,v-low[i])*.010);
    double blend=edge*(1-.80*lip)*(1-.58*Clamp(sheen));
    double smooth=blend*(.58*(low[i]-v)+.84*(mid[i]-low[i])+.42*(wide[i]-mid[i]));
    double sculpt=-10-14*G(x-514+.17*(y-635),y-630,37,103)
       -10*G(x-625,y-666,24,61)-12*G(x-550,y-794,62,17)
       -12*G(x-533,y-990,84,19)-15*G(x-317,y-839,92,119)
       -9*G(x-795,y-892,82,99)+8*G(x-566,y-1050,72,44)
       +11*G(x-578+.15*(y-600),y-600,22,97)+7*cheeks
       -9*G(x-406,y-600,64,8)-10*G(x-763,y-649-.23*(x-760),68,9);
    double pink=G(x-319,y-645,109,71)+G(x-813,y-703,93,69);
    double amount=f[i]*strength*Clamp((mark-11)/5);
    for(int c=0;c<3;c++){
     double color=c==0?5+pink*1.5:c==1?-4-pink*6:-3+pink*4;
     double t=a[j+c]+smooth+(sculpt+color)*Clamp(v/112)*(1-.52*lip);
     t+=((c==1?247:255)-t)*Clamp(shine*(c==1?.94:1));
     o[j+c]=(byte)Math.Round(255*Clamp((a[j+c]+amount*(t-a[j+c]))/255));
    }
   }
   Read(crop,local,true,o);crop.Save(dir+"/face.png",ImageFormat.Png);
   using(var sheet=new Bitmap(1600,960))
   using(var g=Graphics.FromImage(sheet)){
    g.Clear(Color.Gray);
    g.InterpolationMode=System.Drawing.Drawing2D.InterpolationMode.HighQualityBicubic;
    g.DrawImage(frame,new Rectangle(0,0,800,960),new Rectangle(3070,1950,800,960),GraphicsUnit.Pixel);
    g.DrawImage(crop,new Rectangle(800,0,800,960),new Rectangle(170,250,800,960),GraphicsUnit.Pixel);
    sheet.Save(dir+"/compare.png",ImageFormat.Png);
   }
   if(full){Read(frame,rect,true,o);frame.Save(dir+"/DSC_2692_pearl.png",ImageFormat.Png);}
  }
 }
}
'@
if(Test-Path $OutDir){throw 'Choose a new test folder'}
$dir=(New-Item -ItemType Directory -Path $OutDir).FullName
[Pearl2692]::Run((Resolve-Path $src).Path,$dir,$Strength,$Full.IsPresent)
@{strength=$Strength;native_crop=@(2900,1700,1150,1200);seed=2692;source_sha256=(Get-FileHash $src).Hash;script_sha256=(Get-FileHash $PSCommandPath).Hash}|ConvertTo-Json|Set-Content "$dir/settings.json" -Encoding utf8

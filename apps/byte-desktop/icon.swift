import AppKit
let dest=URL(fileURLWithPath:CommandLine.arguments[1])
for side in [16,32,128,256,512] {
  for scale in [1,2] {
    let n=side*scale
    let img=NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:n,pixelsHigh:n,bitsPerSample:8,samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,bytesPerRow:0,bitsPerPixel:0)!
    NSGraphicsContext.current=NSGraphicsContext(bitmapImageRep:img)
    let c=NSGraphicsContext.current!.cgContext
    c.scaleBy(x:CGFloat(n)/1024,y:CGFloat(n)/1024)
    let b=NSRect(x:92,y:92,width:840,height:840)
    let shape=NSBezierPath(roundedRect:b,xRadius:194,yRadius:194)
    NSGradient(starting:NSColor(srgbRed:0.18,green:0.22,blue:0.34,alpha:1),ending:NSColor(srgbRed:0.05,green:0.06,blue:0.10,alpha:1))!.draw(in:shape,angle:270)
    NSColor(white:1,alpha:0.2).setStroke();shape.lineWidth=6;shape.stroke()
    NSColor.white.setFill()
    for r: [CGFloat] in [[288,252,123,520],[410,664,230,108],[410,459,230,108],[410,252,230,108],[589,560,109,121],[589,345,136,123]] {
      NSRect(x:r[0],y:r[1],width:r[2],height:r[3]).fill()
    }
    NSColor(srgbRed:0.55,green:0.75,blue:1,alpha:1).setFill()
    NSRect(x:684,y:717,width:92,height:92).fill()
    let name="icon_\(side)x\(side)"+(scale==2 ? "@2x" : "")+".png"
    try img.representation(using:.png,properties:[:])!.write(to:dest.appendingPathComponent(name))
  }
}

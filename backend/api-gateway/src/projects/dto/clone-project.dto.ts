import { IsOptional, IsString } from 'class-validator';
import { ApiProperty } from '@nestjs/swagger';

export class CloneProjectDto {
    @ApiProperty({
        description: 'Specific commit SHA to clone',
        example: 'abc123def456',
        required: false
    })
    @IsOptional()
    @IsString()
    commitSha?: string;

    @ApiProperty({
        description: 'Branch to clone',
        example: 'develop',
        required: false
    })
    @IsOptional()
    @IsString()
    branch?: string;

    @ApiProperty({
        description: 'Include submodules',
        example: true,
        default: true,
        required: false
    })
    @IsOptional()
    includeSubmodules?: boolean = true;

    @ApiProperty({
        description: 'Include LFS objects',
        example: true,
        default: true,
        required: false
    })
    @IsOptional()
    includeLfs?: boolean = true;
}
